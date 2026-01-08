import argparse
import logging
import os

from CtxBugGen.class_level_obfuscate import ObfuscateUtils
from CtxBugGen.perturb import MASK_MAP
from edits.TreeConstructor import TreeConstructor
from globals import Globals
from utils import FileUtils, DataUtils, LogUtils

logger = LogUtils.get_logger(__name__, logging.INFO)

class PromptBuilder:
    def __init__(self, task, method, template_name):
        self.task = task
        self.method = method
        template_path = os.path.join(Globals.PROMPT_TEMPLATE_DIR, f"{template_name}.txt")
        self.template = FileUtils.read_file_as_string(template_path)

    def generate_context(self):
        # class-level context
        import_str = '\n'.join(self.task['import_statement'])
        constructors = self.task['class_constructor'].split('\n')
        constructors[0] += "\n" + self.task['class_description']
        constructor_str = '\n'.join(constructors)
        class_context = import_str + '\n' + constructor_str

        # method-level context
        method_context = ""
        for method in self.task['methods_info']:
            # skip the target method
            if method['method_name'] == self.method['method_name']:
                pass
            else:
                method_code = method['solution_code']
                if DataUtils.is_dependent(method, self.method) == 1:
                    continue
                else:
                    method_context += "    " + method_code + "\n\n"

        context = class_context + "\n" + method_context
        return context


def build_cloze_prompts(builder: PromptBuilder):
    task_id = builder.task['task_id']
    method_name = builder.method['method_name']
    namespace = f"{task_id}/{method_name}"
    tmp_dir = os.path.join(Globals.PERTURBED_DIR, 'initial', str(task_id), str(method_name))
    perturbed = FileUtils.load_json(os.path.join(tmp_dir, 'perturbed_code.json'))
    obfus_map_for_text = FileUtils.load_json(os.path.join(tmp_dir, 'obfuscated_map_for_text.json'))
    prompts = []
    cnt = 0
    for ele_type, code_list in perturbed.items():
        if ele_type == 'library':
            continue
        method_description = DataUtils.extract_description(
            builder.method['method_description'],
            False if ele_type == 'parameters' else True,
            False if ele_type == 'return' else True
        )
        obfuscated_desc = '\n'.join(ObfuscateUtils.obfuscate_text(method_description, obfus_map_for_text))
        if cnt == 2:
            logger.info(f"\n{obfuscated_desc}")
        cnt += 1
        for i, code in enumerate(code_list):
            input_dict = {
                "METHOD_NAME": method_name,
                "METHOD_DESCRIPTION": obfuscated_desc,
                "PROVIDED_CODE": code,
                "MASK_TOKEN": MASK_MAP.get(ele_type, '<INFILL>')
            }
            prompts.append({
                'namespace': f'{namespace}/{ele_type}/{i}',
                'prompt': {
                    'system_prompt': "You are a helpful assistant.",
                    'instruction_prompt': builder.template.format(**input_dict)
                }
            })
    return prompts


def build_cloze_prompts_for_lib(builder: PromptBuilder):
    task_id = builder.task['task_id']
    method_name = builder.method['method_name']
    namespace = f"{task_id}/{method_name}"
    tmp_dir = os.path.join(Globals.PERTURBED_DIR, 'initial', str(task_id), str(method_name))
    perturbed = FileUtils.load_json(os.path.join(tmp_dir, 'perturbed_code.json'))
    obfus_map_for_text = FileUtils.load_json(os.path.join(tmp_dir, 'obfuscated_map_for_text.json'))

    prompts = []
    for ele_type, code_list in perturbed.items():
        method_description = DataUtils.extract_description(builder.method['method_description'])
        obfuscated_desc = '\n'.join(ObfuscateUtils.obfuscate_text(method_description, obfus_map_for_text))
        lib_deps = builder.method['dependencies']['lib_dependencies']
        if ele_type == 'library' and len(lib_deps) > 0:
            for i, code in enumerate(code_list):
                input_dict = {
                    "METHOD_NAME": method_name,
                    "METHOD_DESCRIPTION": obfuscated_desc,
                    "PROVIDED_CODE": code,
                    "MASK_TOKEN": MASK_MAP[ele_type],
                    "LIB_DEPS": ', '.join([f"`{dep}`" for dep in lib_deps])
                }
                prompts.append({
                    'namespace': f'{namespace}/{ele_type}/{i}',
                    'prompt': {
                        'system_prompt': "You are a helpful assistant.",
                        'instruction_prompt': builder.template.format(**input_dict)
                    }
                })
    return prompts

def build_bug_injection_prompts(builder: PromptBuilder, ctxbug_item):
    task_id = builder.task['task_id']
    method_name = builder.method['method_name']
    namespace = f"{task_id}/{method_name}"

    initial_path = os.path.join(Globals.PERTURBED_DIR, 'initial', str(task_id), str(method_name))
    solution_code_path = os.path.join(initial_path, 'solution_code.py')
    solution_code = FileUtils.read_file_as_string(solution_code_path)

    prompts = []
    for ele_key, data_item in ctxbug_item.items():
        parts = ele_key.split('_')
        idx = parts[-1]
        ele_type = '_'.join(parts[:-1])
        target_items = data_item['items']
        perturb_list = []
        for item in target_items:
            node = item['node']
            _, start, end = TreeConstructor.parse_node(node)
            perturb_list.append(([start, end], '<START> ' + solution_code[start:end] + ' <END>'))

        perturbed_code = solution_code
        for r, replace_token in reversed(perturb_list):
            start, end = r
            perturbed_code = perturbed_code[:start] + replace_token + perturbed_code[end:]

        method_description = DataUtils.extract_description(builder.method['method_description'])
        input_dict = {
            "TOKEN_TYPE": ele_type,
            "METHOD_NAME": method_name,
            "METHOD_DESCRIPTION": method_description,
            "PROVIDED_CODE": perturbed_code,
            "CLASS_NAME": builder.task['class_name'],
            "CLASS_CONTEXT": builder.generate_context()
        }
        prompts.append({
            'namespace': f'{namespace}/{ele_type}/{idx}',
            'prompt': {
                'system_prompt': "You are a helpful assistant.",
                'instruction_prompt': builder.template.format(**input_dict)
            }
        })
    return prompts


def build(template_name, output_file, data_model):
    tasks = FileUtils.load_json(Globals.CLASSEVAL_DATA_FILE)
    CtxBugGen = FileUtils.load_json(os.path.join(Globals.BENCHMARK_DIR, f'CtxBugGen-{data_model}.json'))
    prompt_path = os.path.join(Globals.PROMPT_DIR, f'{output_file}.jsonl')
    prompts = []

    for task in tasks:
        task_id = task['task_id']
        for method in task['methods_info']:
            builder = PromptBuilder(task, method, template_name)
            method_name = method['method_name']
            namespace = f"{task_id}/{method_name}"
            logger.info(f'Visiting {namespace}...')
            if template_name == 'adapt' or template_name == 'infill' or template_name == 'debug':
                if namespace not in CtxBugGen:
                    continue
                for ele_key, data_item in CtxBugGen[namespace].items():
                    parts = ele_key.split('_')
                    ele_type = '_'.join(parts[:-1])
                    idx = int(parts[-1])
                    prompt_item_path = os.path.join(Globals.PERTURBED_DIR, str(data_model), str(task_id), str(method_name),
                                                    str(ele_key), 'class', template_name, 'prompt_item.json')
                    if not os.path.exists(prompt_item_path):
                        continue
                    prompt_item = FileUtils.load_json(prompt_item_path)
                    input_dict = {
                        "METHOD_NAME": method_name,
                        "CLASS_NAME": 'ClassName',
                        "METHOD_DESCRIPTION": prompt_item['description'],
                        "PROVIDED_CODE": prompt_item['code'],
                        "CLASS_CONTEXT": prompt_item['class_context']
                    }
                    prompts.append({
                        'namespace': f"{namespace}/{ele_type}/{idx}",
                        'prompt': {
                            'system_prompt': "You are a helpful assistant.",
                            'instruction_prompt': builder.template.format(**input_dict)
                        }
                    })
            elif template_name == 'adapt-cot':
                if namespace not in CtxBugGen:
                    continue
                for ele_key, data_item in CtxBugGen[namespace].items():
                    parts = ele_key.split('_')
                    ele_type = '_'.join(parts[:-1])
                    idx = int(parts[-1])
                    prompt_item_path = os.path.join(Globals.PERTURBED_DIR, str(data_model), str(task_id),
                                                    str(method_name),
                                                    str(ele_key), 'class', 'adapt', 'prompt_item.json')
                    if not os.path.exists(prompt_item_path):
                        continue
                    prompt_item = FileUtils.load_json(prompt_item_path)
                    input_dict = {
                        "METHOD_NAME": method_name,
                        "CLASS_NAME": 'ClassName',
                        "METHOD_DESCRIPTION": prompt_item['description'],
                        "PROVIDED_CODE": prompt_item['code'],
                        "CLASS_CONTEXT": prompt_item['class_context']
                    }
                    prompts.append({
                        'namespace': f"{namespace}/{ele_type}/{idx}",
                        'prompt': {
                            'system_prompt': "You are a helpful assistant.",
                            'instruction_prompt': builder.template.format(**input_dict)
                        }
                    })
            elif template_name == 'cloze':
                prompts += build_cloze_prompts(builder)
            elif template_name == 'cloze-lib':
                prompts += build_cloze_prompts_for_lib(builder)
            elif template_name == 'inject-bug':
                if namespace not in CtxBugGen:
                    continue
                prompts += build_bug_injection_prompts(builder, CtxBugGen[namespace])
            else:
                raise Exception(f'Unknown template name {template_name}')

    FileUtils.dump_jsonl(prompts, prompt_path)
    logger.info(f'Write {len(prompts)} {template_name} prompts successfully to {prompt_path}.')

def init_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("--template_name", type=str, required=True)
    parser.add_argument("--output_file", type=str, required=True)
    parser.add_argument("--data_model", type=str, required=True)

    args = parser.parse_args()
    logger.info(f'Run command with arguments: {args}')
    return args

if __name__ == '__main__':
    arguments = init_args()
    build(arguments.template_name, arguments.output_file, arguments.data_model.split('-')[0])
