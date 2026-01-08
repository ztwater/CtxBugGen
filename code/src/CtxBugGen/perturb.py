import builtins
import logging
import os
import re

from edits.Tree import Tree
from edits.TreeConstructor import TreeConstructor
from globals import Globals
from utils import FileUtils, LogUtils, DataUtils, LangUtils

logger = LogUtils.get_logger(__name__, logging.DEBUG)

MASK_MAP = {
    'parameters': '<PARAMS>',
    'return': '<RETURN>',
    'string': '<INFILL>',
    'number': '<INFILL>',
    'boolean': '<INFILL>',
    'other_const': '<INFILL>',
    'operator': '<INFILL>',
    'conditional': '<INFILL>',
    'call': '<INFILL>',
    'operation': '<INFILL>',
    'context': '<INFILL>',  # include attributes and methods
    'identifier': '<VAR>',
    'library': '<INFILL>'
}

builtin_calls = [name for name in dir(builtins) if callable(getattr(builtins, name)) and not name.startswith('_')]
types_to_check = [list, str, dict, set, tuple, int, float, bytes]
type_calls = set()
for type_obj in types_to_check:
    methods = [method for method in dir(type_obj) if not method.startswith('_')]
    # type_calls[type_obj.__name__] = methods
    type_calls.update(methods)

class Perturbator:
    def __init__(self, code, ast_file, ast, class_name):
        self.class_name = class_name
        self.code = code
        self.ast_file = ast_file
        self.ast = ast

        self.node_dict = {
            'parameters': [],
            'return': [],

            'string': [],
            'number': [],
            'boolean': [],
            'other_const': [],
            'operator': [],

            'context': [],  # include attributes and methods
            'identifier': [],

            'conditional': [],
            'call': [],
            'operation': [],

            'library': []
        }
        self.identifiers = dict()
        self.methods = dict()
        self.self_param_range = None

    def traverse(self, tree: Tree):
        node = self.ast_file[tree.lineno][1].strip()
        start, end = tree.index_range
        if tree.label == 'function_definition':
            # skip the method name
            for child in tree.children[1:]:
                self.traverse(child)
            return
        if tree.label == 'parameters':
            self.node_dict['parameters'].append({'node': node, 'range': [start + 1, end - 1]})
            for child in tree.children:
                if child.label == 'identifier':
                    self.identifiers.setdefault(child.text, [])
                    self.identifiers[child.text].append(child.index_range)
                else:
                    first_identifier, parent = self.find_first_identifier(child)
                    if first_identifier is not None:
                        self.identifiers[first_identifier.text] = [child.index_range]
                    else:
                        raise Exception(f'Found parameter with unknown prefix: {child.text}')
            if len(tree.children) > 0 and tree.children[0].text == 'self':
                if len(tree.children) > 1:
                    end_idx = tree.children[1].index_range[0]
                else:
                    end_idx = tree.children[0].index_range[1]
                self.self_param_range = [tree.children[0].index_range[0], end_idx]
            return
        if tree.label == 'return_statement':
            self.node_dict['return'].append({'node': node, 'range': [start, end]})
            for child in tree.children:
                self.traverse(child)
            return
        if LangUtils.get_subtype(tree.label) == 'literal':
            if tree.label == 'string':
                self.node_dict['string'].append({'node': node, 'range': [start, end]})
            elif tree.label == 'integer' or tree.label == 'float':
                self.node_dict['number'].append({'node': node, 'range': [start, end]})
            elif tree.label == 'true' or tree.label == 'false':
                self.node_dict['boolean'].append({'node': node, 'range': [start, end]})
            else:
                self.node_dict['other_const'].append({'node': node, 'range': [start, end]})
            return
        if LangUtils.get_subtype(tree.label) == 'operator' and \
                tree.label not in ["assignment_operator_literal", "comparison_operator_literal",
                                   "is not", "not in", "is", "not"]:
            self.node_dict['operator'].append({'node': node, 'range': [start, end]})
            return
        if tree.label == 'if_statement' or tree.label == 'elif_clause' or tree.label == 'while_statement':
            if tree.label == 'if_statement':
                condition = tree.children[0]
            else:
                condition = tree.children[1]
            if condition.index_range not in self.get_all_ranges() and \
                    condition.label not in ['attribute', 'call']:
                self.node_dict['conditional'].append({
                    'node': self.ast_file[condition.lineno][1].strip(),
                    'range': condition.index_range
                })
            for child in tree.children:
                self.traverse(child)
            return
        if tree.label == 'attribute':
            first_identifier, parent = self.find_first_identifier(tree)
            if first_identifier is not None:
                if first_identifier.text == 'self' or \
                        first_identifier.text == self.class_name:
                    self.identifiers.setdefault(first_identifier.text, [])
                    self.identifiers[first_identifier.text].append(first_identifier.index_range)
                    second_identifier = parent.children[1]
                    assert second_identifier.label == 'identifier'
                    self.identifiers.setdefault(second_identifier.text, [])
                    self.identifiers[second_identifier.text].append(second_identifier.index_range)
                    self.node_dict['context'].append({'node': node, 'range': [start, end], 'type': 'attribute'})
                else:
                    # if an identifier is a variable (not a lib), it should exist before
                    if first_identifier.text in self.identifiers:
                        self.node_dict['identifier'].append({
                            'node': self.ast_file[first_identifier.lineno][1].strip(),
                            'range': first_identifier.index_range
                        })
                        self.identifiers[first_identifier.text].append(first_identifier.index_range)
                    else:
                        self.node_dict['library'].append({'node': node, 'range': [start, end]})
            return
        if tree.label == 'call':
            first_identifier, parent = self.find_first_identifier(tree)
            if first_identifier is not None:
                if first_identifier.text == 'self' or \
                        first_identifier.text == self.class_name:
                    if first_identifier == tree.children[0].children[0]:
                        self.methods.setdefault(parent.text, [])
                        self.methods[parent.text].append(parent.index_range)
                        self.node_dict['context'].append({'node': node, 'range': [start, end], 'type': 'method'})
                    else:
                        second_identifier = parent.children[1]
                        assert second_identifier.label == 'identifier'
                        self.identifiers.setdefault(second_identifier.text, [])
                        self.identifiers[second_identifier.text].append(second_identifier.index_range)
                        self.node_dict['context'].append({'node': node, 'range': [start, end], 'type': 'attribute'})
                else:
                    # perturb for the entire call
                    if [start, end] not in self.get_all_ranges():
                        self.node_dict['call'].append({'node': node, 'range': [start, end]})
                    last_identifier = self.find_last_identifier(tree.children[0])
                    assert last_identifier is not None
                    # if an identifier is a variable (not a lib), it should exist before
                    if first_identifier.text in self.identifiers:
                        self.node_dict['identifier'].append({
                            'node': self.ast_file[first_identifier.lineno][1].strip(),
                            'range': first_identifier.index_range
                        })
                        self.identifiers[first_identifier.text].append(first_identifier.index_range)
                        # library call from an object, then it should not be calls of python built-in types
                        if last_identifier.text not in type_calls:
                            self.node_dict['library'].append({'node': node, 'range': [start, end]})
                    else:
                        # direct call, then it should be python built-in functions
                        if last_identifier.text not in builtin_calls:
                            self.node_dict['library'].append({'node': node, 'range': [start, end]})
            else:
                if [start, end] not in self.get_all_ranges():
                    self.node_dict['call'].append({'node': node, 'range': [start, end]})
            for child in tree.children[1:]:  # traverse the argument list
                self.traverse(child)
            return
        # if tree.label == 'assignment' or tree.label == 'augmented_assignment':
        if tree.label == 'assignment':
            right_value = tree.children[2]
            if not right_value.is_leaf_node() and right_value.label not in ['attribute', 'call']:
                if right_value.index_range not in self.get_all_ranges():
                    self.node_dict['operation'].append({
                        'node': self.ast_file[right_value.lineno][1].strip(),
                        'range': right_value.index_range
                    })
            for child in tree.children:
                self.traverse(child)
            return
        if tree.label == 'identifier':
            if tree.text not in self.identifiers:
                self.identifiers.setdefault(tree.text, [])
            else:
                self.node_dict['identifier'].append({'node': node, 'range': [start, end]})
            self.identifiers[tree.text].append(tree.index_range)
            return
        for child in tree.children:
            self.traverse(child)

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

    def find_last_identifier(self, tree):
        """
        Select the last identifier from a nested call tree.
        """
        if tree.label == 'identifier':
            return tree
        else:
            if len(tree.children) == 0:
                logger.warning(f"Do not find identifier from {tree.label}: {tree.text}")
                return None
            return self.find_last_identifier(tree.children[-1])

    def get_all_ranges(self):
        all_ranges = []
        for items in self.node_dict.values():
            for item in items:
                if item['range'] not in all_ranges:
                    all_ranges.append(item['range'])
        return all_ranges

    def perturb(self, ele_type, obfuscate_list):
        logger.debug(f'Perturbing {ele_type}')
        if ele_type != 'library' and len(self.node_dict[ele_type]) == 0:
            return []
        perturb_list = []
        if ele_type in ['conditional', 'call', 'operation']:
            text_groups = self.group_items_by_text(ele_type)
            for text_group in text_groups:
                replace_list = [(item['range'], MASK_MAP[ele_type]) for item in text_group]
                merged_list = self.merge_obfuscation_and_perturbation(replace_list, obfuscate_list)
                perturb_list.append(merged_list)
        else:
            replace_list = [(item['range'], MASK_MAP[ele_type]) for item in self.node_dict[ele_type]]
            # unify the format
            self.node_dict[ele_type] = [self.node_dict[ele_type]] if len(self.node_dict[ele_type]) > 0 else []
            if ele_type == 'context' and self.self_param_range is not None:
                replace_list.append((self.self_param_range, ''))
            merged_list = self.merge_obfuscation_and_perturbation(replace_list, obfuscate_list)
            if len(merged_list) > 0:
                perturb_list.append(merged_list)
        # logger.debug(perturb_list)
        code_list = []
        if len(perturb_list) == 0:
            return code_list
        for merged_list in perturb_list:
            code = self.code
            for r, replace_token in reversed(merged_list):
                start, end = r
                code = code[:start] + replace_token + code[end:]
            code_list.append(code)
        return code_list

    def group_items_by_text(self, ele_type):
        text_groups = {}
        for item in self.node_dict[ele_type]:
            text = re.sub(r'\s+', r' ', self.code[item['range'][0]:item['range'][1]])
            text_groups.setdefault(text, [])
            text_groups[text].append(item)
        if len(text_groups) < len(self.node_dict[ele_type]):
            logger.info(f"Found duplicate items: {[v for v in text_groups.values() if len(v) > 1]}")
        grouped_items = sorted(text_groups.values(), key=lambda x: x[0]['range'][0])
        self.node_dict[ele_type] = grouped_items
        return grouped_items

    @staticmethod
    def merge_obfuscation_and_perturbation(replace_list, obfuscate_list):
        for ob_item in obfuscate_list:
            overlapped = False
            for replace_item in replace_list:
                if ob_item[0][0] >= replace_item[0][0] and ob_item[0][1] <= replace_item[0][1]:
                    overlapped = True
            if not overlapped:
                replace_list.append(ob_item)
        return sorted(replace_list, key=lambda x: x[0][0])

    def build_obfuscate_maps(self):
        obfuscate_list = []
        obfuscate_map_for_text = {'text': {}, 'params': {}}
        deobfuscate_map = dict()
        for i, item in enumerate(self.identifiers.items()):
            identifier, range_list = item
            obfuscated = f'var_{i}'
            for r in range_list:
                obfuscate_list.append((r, obfuscated))
            name_parts = identifier.split('.')
            if len(name_parts) > 1:
                obfuscate_map_for_text['text'][f'self.{name_parts[1]}'] = obfuscated
                obfuscate_map_for_text['text'][f'{self.class_name}.{name_parts[1]}'] = obfuscated
            else:
                obfuscate_map_for_text['params'][identifier] = obfuscated
            deobfuscate_map[obfuscated] = identifier
        for method, range_list in self.methods.items():
            method_name = method.split('.')[-1]
            obfuscated = f'func_{method_name}'
            obfuscate_map_for_text['text'][f'self.{method_name}'] = obfuscated
            obfuscate_map_for_text['text'][f'{self.class_name}.{method_name}'] = obfuscated
            for r in range_list:
                obfuscate_list.append((r, obfuscated))
            deobfuscate_map[obfuscated] = method
        obfuscate_list = sorted(obfuscate_list, key=lambda x: x[0][0])
        return obfuscate_list, obfuscate_map_for_text, deobfuscate_map

def run_perturbation(start=0, end=100):
    tasks = FileUtils.load_json(Globals.CLASSEVAL_DATA_FILE)
    for task in tasks[start:end]:
        task_id = task['task_id']
        for method in task['methods_info']:
            method_name = method['method_name']
            namespace = f"{task_id}/{method_name}"
            logger.debug(f"Visiting {namespace}")
            tmp_dir = os.path.join(Globals.PERTURBED_DIR, 'initial', str(task_id), str(method_name))
            os.makedirs(tmp_dir, exist_ok=True)

            solution_code = DataUtils.extract_oracle_method(method['solution_code'])
            code_path = os.path.join(tmp_dir, 'solution_code.py')
            FileUtils.write_file(solution_code, code_path)

            ast_file_path = os.path.join(tmp_dir, 'ast.txt')
            os.system(f"gumtree parse {code_path} -g python-treesitter-ng > {ast_file_path}")
            ast_file = FileUtils.read_ast_file(ast_file_path)
            code = FileUtils.read_file_as_string(code_path)
            ast = TreeConstructor.parse_tree(code, ast_file)

            perturbator = Perturbator(solution_code, ast_file, ast, task['class_name'])
            perturbator.traverse(ast)

            obfus_list, obfus_map_for_text, deobfus_map = perturbator.build_obfuscate_maps()

            perturbed_code_dict = {}
            for ele_type in MASK_MAP:
                perturbed_code_list = perturbator.perturb(ele_type, obfus_list)
                perturbed_code_dict[ele_type] = [code for code in perturbed_code_list]

            FileUtils.dump_json(perturbator.node_dict, os.path.join(tmp_dir, 'perturbed_data.json'))
            FileUtils.dump_json(perturbed_code_dict, os.path.join(tmp_dir, 'perturbed_code.json'))
            FileUtils.dump_json(obfus_map_for_text, os.path.join(tmp_dir, 'obfuscated_map_for_text.json'))
            FileUtils.dump_json(deobfus_map, os.path.join(tmp_dir, 'deobfuscate_map.json'))

if __name__ == '__main__':
    run_perturbation()
