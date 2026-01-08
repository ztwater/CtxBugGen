import argparse
import logging
import os
import re

from edits.Tree import Tree
from edits.TreeConstructor import TreeConstructor
from globals import Globals
from utils import FileUtils, LogUtils, DataUtils

logger = LogUtils.get_logger(__name__, logging.DEBUG)

class ClassObfuscator:
    def __init__(self, data_model, task, reused_code, method_name, idx, mode):
        self.task = task
        self.class_name = task['class_name']
        self.reused_code = reused_code
        self.method_name = method_name
        self.method_item = [item for item in self.task['methods_info']
                            if item['method_name'] == method_name][0]
        self.ele_type = idx.split('_')[0]
        class_level_path = os.path.join(Globals.PERTURBED_DIR, str(data_model),
                                        str(self.task['task_id']), str(self.method_name), str(idx), 'class')
        # if os.path.exists(class_level_path):
        #     shutil.rmtree(class_level_path)
        self.working_dir = os.path.join(class_level_path, str(mode))
        os.makedirs(self.working_dir, exist_ok=True)

        self.ast, self.ast_file, self.class_code, self.method_desc = self.create_class_ast()

        self.classes = dict()       # class name
        self.attributes = dict()    # attribute name
        self.methods = dict()       # method calls
        self.method_names = dict()  # method names in declarations
        self.identifiers = dict()   # all vars + attr for 'wiring' task
        self.functions = dict()     # method calls for 'wiring' task

    def create_class_ast(self):
        constructor_lines = '\n'.join([line for line in self.task['class_constructor'].splitlines()
                                       if line.strip() != '@staticmethod'])
        class_code = DataUtils.format_code(constructor_lines) + "\n\n" + self.reused_code
        constructor_desc = DataUtils.extract_description(self.task['class_constructor'])
        target_desc = DataUtils.extract_description(self.method_item['method_description'])
        method_desc = {
            '__init__': constructor_desc,
            self.method_name: target_desc
        }
        for method in self.task['methods_info']:
            # skip the target method
            if method['method_name'] == self.method_name:
                continue
            else:
                method_code = DataUtils.extract_oracle_method(method['solution_code'])
                if DataUtils.is_dependent(method, self.method_item) == 1:
                    continue
                else:
                    class_code += ("\n\n" + method_code)
                    method_desc[method['method_name']] = DataUtils.extract_description(method['method_description'])
        class_code_path = os.path.join(self.working_dir, 'class_code.py')
        FileUtils.write_file(class_code, class_code_path)

        class_ast_path = os.path.join(self.working_dir, f"class_ast.txt")
        os.system(f"gumtree parse {class_code_path} -g python-treesitter-ng > {class_ast_path}")

        class_ast_file = FileUtils.read_ast_file(class_ast_path)
        class_ast = TreeConstructor.parse_tree(class_code, class_ast_file)
        return class_ast, class_ast_file, class_code, method_desc

    def traverse(self, tree: Tree, is_target=False):
        if tree.label == 'class_definition':
            class_identifier = tree.children[1]
            self.classes[class_identifier.text] = [class_identifier.index_range]
            self.traverse(tree.children[-1])
            return
        if tree.label == 'function_definition':
            method_identifier = tree.children[0]
            if method_identifier.text == self.method_name:
                for child in tree.children[1:]:
                    self.traverse(child, True)
                return
            elif method_identifier.label == 'ERROR':  # sub-function named def self._select( in ClassEval_23
                text = method_identifier.text
                # parameter_start_idx = method_identifier.index_range[1]
                # param_node_idx = 2
                for idx, child in enumerate(tree.children[1:]):
                    if child.label == 'parameters':
                        parameter_start_idx = child.index_range[0]
                        param_node_idx = idx + 1
                        break
                    text += child.text
                self.method_names[text] = [[method_identifier.index_range[0], parameter_start_idx]]
                for child in tree.children[param_node_idx:]:
                    self.traverse(child)
                return
            elif method_identifier.text != '__init__':  # keep the method name of constructor
                self.method_names[method_identifier.text] = [method_identifier.index_range]
            for child in tree.children[1:]:
                self.traverse(child)
            return
        if tree.label == 'parameters':
            for child in tree.children:
                if child.label == 'identifier':
                    parameter = child
                elif child.label == 'attribute':
                    if is_target and self.ele_type == 'parameter':
                        self.identifiers.setdefault(child.text, [])
                        self.identifiers[child.text].append(child.index_range)
                        continue
                    else:
                        raise Exception(f'Found attribute in parameters: {child.text}')
                else:
                    parameter, _ =  self.find_first_identifier(child)
                if parameter is None:
                    if child.label == 'list_splat_pattern':  # '*arg'
                        parameter = child.children[1]
                        assert parameter.label == 'identifier'
                    else:
                        raise Exception(f'Found parameter with unknown prefix: {child.text}')
                if parameter.text != 'self':
                    self.identifiers.setdefault(parameter.text, [])
                    self.identifiers[parameter.text].append(parameter.index_range)
            return
        if tree.label == 'call':
            first_identifier, parent = self.find_first_identifier(tree)
            if first_identifier is not None:
                if first_identifier.text == 'self' or \
                        first_identifier.text == self.class_name:
                    first_child = tree.children[0]
                    if len(first_child.children) == 0:  # generated ClassName() or self() ...
                        self.functions.setdefault(first_child.text, [])
                        self.functions[first_child.text].append(first_child.index_range)
                    else:
                        first_grandchild = tree.children[0].children[0]
                        if first_identifier == first_grandchild:  # method or calls of attribute
                            if is_target and self.ele_type == 'context':
                                self.functions.setdefault(parent.text, [])
                                self.functions[parent.text].append(parent.index_range)
                            else:
                                self.methods.setdefault(parent.text, [])
                                self.methods[parent.text].append(parent.index_range)
                        else:
                            if is_target and self.ele_type in ['parameters', 'context']:
                                self.identifiers.setdefault(parent.text, [])
                                self.identifiers[parent.text].append(parent.index_range)
                            else:
                                self.attributes.setdefault(parent.text, [])
                                self.attributes[parent.text].append(parent.index_range)
                else:
                    # if an identifier is a variable (not a lib), it should exist before
                    if first_identifier.text in self.identifiers:
                        self.identifiers[first_identifier.text].append(first_identifier.index_range)
            for child in tree.children[1:]:  # traverse the argument list
                self.traverse(child, is_target)
            return
        if tree.label == 'attribute':
            first_identifier, parent = self.find_first_identifier(tree)
            if first_identifier is not None:
                if first_identifier.text == 'self' or \
                        first_identifier.text == self.class_name:
                    if is_target and self.ele_type in ['parameters', 'context']:
                        self.identifiers.setdefault(parent.text, [])
                        self.identifiers[parent.text].append(parent.index_range)
                    else:
                        self.attributes.setdefault(parent.text, [])
                        self.attributes[parent.text].append(parent.index_range)
                else:
                    # if an identifier is a variable (not a lib), it should exist before
                    if first_identifier.text in self.identifiers:
                        self.identifiers[first_identifier.text].append(first_identifier.index_range)
            return
        if tree.label == 'identifier':
            self.identifiers.setdefault(tree.text, [])
            self.identifiers[tree.text].append(tree.index_range)
            return
        if tree.label == 'decorator':
            return
        for child in tree.children:
            self.traverse(child, is_target)

    def find_first_identifier(self, tree):
        """
        Select the first identifier from a nested attribute/call tree.
        """
        if len(tree.children) == 0:
            logger.warning(f"Do not find identifier from {tree.label}: {tree.text}")
            return None, None
        first_child = tree.children[0]
        if first_child.label == 'attribute':
            return self.find_first_identifier(first_child)
        elif first_child.label == 'call':
            return self.find_first_identifier(first_child)
        elif first_child.label == 'subscript':
            return self.find_first_identifier(first_child)
        elif first_child.label == 'identifier':
            return first_child, tree
        elif first_child.label == 'default_parameter':
            return self.find_first_identifier(first_child)
        else:
            logger.warning(f"Unseen ast node type {first_child.label}: {tree.text}")
            return None, None

    def build_obfuscate_maps(self):
        obfuscate_list = []
        obfuscate_map_for_text = {'text': {}, 'params': {}}
        deobfuscate_map = dict()
        method_name_map = dict()
        for class_name, range_list in self.classes.items():
            for r in range_list:
                obfuscate_list.append((r, 'ClassName'))
            obfuscate_map_for_text['text'][class_name] = 'ClassName'
            deobfuscate_map[f'ClassName'] = f'{class_name}'  # TODO: check
        for i, item in enumerate(self.method_names.items()):
            method_name, range_list = item
            for r in range_list:
                method_name_map[method_name] = f'method_{i}'
                obfuscate_list.append((r, method_name_map[method_name]))
            deobfuscate_map[method_name_map[method_name]] = method_name

        reference_dicts = [self.identifiers, self.functions, self.attributes, self.methods]
        obfuscated_names = ['var', 'func', 'attr', 'method']
        for i, reference_dict in enumerate(reference_dicts):
            for idx, item in enumerate(reference_dict.items()):
                original_name, range_list = item
                for r in range_list:
                    name_parts = original_name.split('.')
                    if len(name_parts) > 1 and ((i == 2 or i == 3) or self.ele_type not in ['parameters', 'context']):
                        prefix = 'self' if name_parts[0] == 'self' else 'ClassName'
                        try:
                            suffix = method_name_map[name_parts[1]] if i == 3 else f'{obfuscated_names[i]}_{idx}'
                        except KeyError:
                            suffix = name_parts[1]
                        obfuscated = f'{prefix}.{suffix}'
                        obfuscate_map_for_text['text'][f'self.{name_parts[1]}'] = obfuscated
                        obfuscate_map_for_text['text'][f'{self.class_name}.{name_parts[1]}'] = obfuscated
                    else:
                        obfuscated = f'{obfuscated_names[i]}_{idx}'
                        if len(name_parts) > 1:
                            obfuscate_map_for_text['text'][f'self.{name_parts[1]}'] = obfuscated
                            obfuscate_map_for_text['text'][f'{self.class_name}.{name_parts[1]}'] = obfuscated
                        elif i == 0 and not name_parts[0] in ['self', 'ClassName']:
                            obfuscate_map_for_text['params'][original_name] = obfuscated
                        elif i == 3:  # invalid calls with 'self', e.g. self[operator]
                            obfuscated = original_name
                    obfuscate_list.append((r, obfuscated))
                    deobfuscate_map[obfuscated] = original_name
        obfuscate_list = sorted(obfuscate_list, key=lambda x: x[0][0], reverse=True)
        return obfuscate_list, obfuscate_map_for_text, deobfuscate_map

    def generate_obfuscated_context(self, obfuscated_code, obfuscate_map_for_text, deobfuscate_map):
        target_desc = ''
        target_lines = []
        context_lines = []
        lines = obfuscated_code.splitlines()
        is_in_target = False
        for i, line in enumerate(lines):
            matches = re.findall(r'^ {4}def\s+(\w+)\s*\(', line)
            if matches:
                if matches[0] == self.method_name: # target method
                    is_in_target = True
                    target_lines.append(line)
                    target_desc = '\n'.join(ObfuscateUtils.obfuscate_text(
                        self.method_desc[self.method_name],
                        obfuscate_map_for_text
                    ))
                else:
                    if matches[0] == '__init__':
                        deobfuscated_method_name = matches[0]
                    else:
                        deobfuscated_method_name = deobfuscate_map[matches[0]]
                    is_in_target = False
                    if re.search(r'\bself\b', line) is None:
                        context_lines.append('    @staticmethod')
                    context_lines.append(line)
                    desc_lines = ObfuscateUtils.obfuscate_text(self.method_desc[deobfuscated_method_name], obfuscate_map_for_text)
                    if len(desc_lines) > 0:
                        context_lines.append("        \"\"\"")
                        context_lines += [' ' * 8 + l for l in desc_lines]
                        context_lines.append("        \"\"\"")
            else:
                if is_in_target:
                    if len(line.strip()) > 0:
                        target_lines.append(line)
                else:
                    context_lines.append(line)
        target_code = '\n'.join(target_lines)
        class_desc = ObfuscateUtils.obfuscate_text(self.task['class_description'], obfuscate_map_for_text)
        context_lines = (self.task['import_statement'] + context_lines[:1] +
                         [' ' * 4 + l for l in class_desc] + context_lines[1:])
        class_context = '\n'.join(context_lines)
        return target_desc, target_code, class_context


class ObfuscateUtils:
    @staticmethod
    def obfuscate_code(code, obfuscate_list):
        for r, replace_name in obfuscate_list:
            code = code[:r[0]] + replace_name + code[r[1]:]
        return code

    @staticmethod
    def deobfuscate(code, deobfuscate_map):
        for key, value in deobfuscate_map.items():
            code = re.sub(rf'\b{key}\b', value, code)
        return code

    @staticmethod
    def obfuscate_text(text, obfuscate_map_for_text):
        for k, v in obfuscate_map_for_text['text'].items():
            text = text.replace(k, v)
        lines = []
        for line in text.splitlines():
            l = line.strip()
            for k, v in obfuscate_map_for_text['params'].items():
                l = re.sub(rf':param\s+({k})\s*:', f':param {v}:', l)
            lines.append(l)
        return lines

def run(data_model, mode, start, end):
    tasks = FileUtils.load_json(Globals.CLASSEVAL_DATA_FILE)
    CtxBugGen = FileUtils.load_json(os.path.join(Globals.BENCHMARK_DIR, f'CtxBugGen-{data_model}.json'))
    for task in tasks[start:end]:
        task_id = task['task_id']
        for method in task['methods_info']:
            method_name = method['method_name']
            namespace = f"{task_id}/{method_name}"
            if namespace not in CtxBugGen:
                continue
            perturbed_items = CtxBugGen[namespace]
            for k, v in perturbed_items.items():
                # not all cases has valid debug case
                if f'code_{mode}' not in v:
                    continue
                code = v[f'code_{mode}']
                logger.debug(f"Visiting {namespace}/{k}")
                obfuscator = ClassObfuscator(data_model, task, code, method_name, k, mode)
                obfuscator.traverse(obfuscator.ast)
                obfuscate_list, obfuscate_map_for_text, deobfuscate_map = obfuscator.build_obfuscate_maps()

                obfuscated_code = ObfuscateUtils.obfuscate_code(obfuscator.class_code, obfuscate_list)
                deobfuscated_code = ObfuscateUtils.deobfuscate(obfuscated_code, deobfuscate_map)
                tmp_dir = os.path.join(Globals.PERTURBED_DIR, str(data_model), str(task_id), str(method_name),
                                       str(k), 'class', str(mode))
                FileUtils.dump_json(deobfuscate_map, os.path.join(tmp_dir, 'deobfuscate_map.json'))
                try:
                    assert obfuscator.class_code == deobfuscated_code
                except AssertionError:
                    logger.debug(obfuscate_list)
                    # logger.debug(obfuscated_code)
                    logger.debug(deobfuscated_code)
                    raise AssertionError
                desc, code, context_code = obfuscator.generate_obfuscated_context(obfuscated_code, obfuscate_map_for_text, deobfuscate_map)
                # convert var to <INFILL> token
                if mode == 'infill':
                    try:
                        replaced = obfuscate_map_for_text['params']['INFILL']
                        code = code.replace(replaced, '<INFILL>')
                    except KeyError:
                        pass
                # logger.debug(code)
                prompt_item = {
                    'description': desc,
                    'code': code,
                    'class_context': context_code
                }
                FileUtils.dump_json(prompt_item, os.path.join(tmp_dir, 'prompt_item.json'))
                # FileUtils.dump_json(target_desc, os.path.join(tmp_dir, 'obfuscate_map_for_text.json'))

def init_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data_model", type=str, required=True)
    parser.add_argument("--mode", type=str, required=True)
    args = parser.parse_args()
    logger.info(f'Run command with args: {args}')
    return args

if __name__ == '__main__':
    arguments = init_args()
    # 'adapt', 'infill', 'debug'
    run(arguments.data_model.split('-')[0], arguments.mode, 0, 100)
