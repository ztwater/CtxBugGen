from collections import OrderedDict
import logging
import os
import re

from class_level_obfuscate import ObfuscateUtils
from edits.parse_edits import EditParserRunner
from globals import Globals
from syntax_match import SyntaxMatcher
from test import run_test, get_test_results
from utils import FileUtils, DataUtils, LogUtils, RunUtils

logger = LogUtils.get_logger(__name__, logging.DEBUG)


def read_output_as_dict(file_name, data_model):
    """
    Extract the method code from LLM's raw output, deobfuscate it and organize it in dictionary format.
    """
    output_file_path = os.path.join(Globals.OUTPUT_DIR, f'{file_name}.jsonl')
    outputs = FileUtils.load_jsonl(output_file_path)
    output_dict = dict()
    for output in outputs:
        task_id, method_name, ele_type, i = output['namespace'].split('/')
        output_dict.setdefault(task_id, dict())
        output_dict[task_id].setdefault(method_name, dict())
        output_dict[task_id][method_name].setdefault(ele_type, [])

        init_dir = os.path.join(Globals.PERTURBED_DIR, 'initial', str(task_id), str(method_name))
        variant_dir = os.path.join(Globals.PERTURBED_DIR, str(data_model), str(task_id), str(method_name),
                                   f'{ele_type}_{i}', 'variant')

        raw_output = output['results'][0]
        changed_code = DataUtils.extract_code_from_raw_output_classeval(raw_output, method_name)
        formatted_changed_code = DataUtils.format_code(changed_code)
        deobfuscate_map = FileUtils.load_json(os.path.join(init_dir, 'deobfuscate_map.json'))
        FileUtils.write_file(formatted_changed_code, os.path.join(variant_dir, f'changed_code_{file_name}.py'))
        formatted_changed_code = ObfuscateUtils.deobfuscate(formatted_changed_code, deobfuscate_map)
        # LLMs may add more obfuscated vars to implement code
        formatted_changed_code = re.sub(r'\bvar_(\d+)\b', r'var_tmp_\1', formatted_changed_code)
        FileUtils.write_file(formatted_changed_code, os.path.join(variant_dir, f'deobfuscated_code_{file_name}.py'))
        output_dict[task_id][method_name][ele_type].append(formatted_changed_code)
    return output_dict

def find_syntax_conflicts(name_string, data_model, test_results):
    tasks = FileUtils.load_json(Globals.CLASSEVAL_DATA_FILE)
    results = read_output_as_dict(name_string, data_model)
    for task in tasks:
        task_id = task['task_id']
        for method in task['methods_info']:
            method_name = method['method_name']
            namespace = f"{task_id}/{method_name}"
            init_dir = os.path.join(Globals.PERTURBED_DIR, 'initial', str(task_id), str(method_name))
            tmp_dir = os.path.join(Globals.PERTURBED_DIR, str(data_model), str(task_id), str(method_name))
            solution_code = FileUtils.read_file_as_string(os.path.join(init_dir, 'solution_code.py'))
            perturbed_data = FileUtils.load_json(os.path.join(init_dir, 'perturbed_data.json'))
            # discard library perturbation when no dependencies on libraries (remove false positives during parsing)
            if 'library' in perturbed_data and len(method['dependencies']['lib_dependencies']) == 0:
                perturbed_data['library'] = []
            for ele_type, items in perturbed_data.items():
                new_items = []
                for i, tmp_items in enumerate(items):
                    logger.debug(f"Visiting {namespace}/{ele_type}_{i}...")
                    # annotate test results
                    tmp_test_results = get_test_results(test_results[task_id][method_name][ele_type][i]['iter_0'])
                    for it in tmp_items:
                        it['test_result'] = tmp_test_results
                    # annotate syntax parsing results
                    variant_dir = os.path.join(tmp_dir, f'{ele_type}_{i}', 'variant')
                    os.makedirs(variant_dir, exist_ok=True)
                    formatted_changed_code = results[task_id][method_name][ele_type][i]
                    parser = EditParserRunner(solution_code, formatted_changed_code, variant_dir).run_gumtree_diff('goal')
                    edit_trees = FileUtils.load_json(os.path.join(variant_dir, 'edit_trees_goal.json'))
                    ast_matcher = SyntaxMatcher(parser)
                    new_items.append(ast_matcher.annotate(tmp_items, edit_trees))
                perturbed_data[ele_type] = new_items
            FileUtils.dump_json(perturbed_data, os.path.join(init_dir, f'matched_result_{name_string}.json'))

def get_stats(name_string, data_model):
    tasks = FileUtils.load_json(Globals.CLASSEVAL_DATA_FILE)
    stats = dict()
    dataset = dict()
    num_code = 0
    syntax_match = 0
    empty_code = 0
    repetitive_code = 0
    manual = 0
    for task in tasks:
        task_id = task['task_id']
        for method in task['methods_info']:
            method_name = method['method_name']
            namespace = f"{task_id}/{method_name}"
            init_dir = os.path.join(Globals.PERTURBED_DIR, 'initial', str(task_id), str(method_name))
            tmp_dir = os.path.join(Globals.PERTURBED_DIR, str(data_model), str(task_id), str(method_name))
            solution_code = FileUtils.read_file_as_string(os.path.join(init_dir, 'solution_code.py'))
            perturbed_data = FileUtils.load_json(os.path.join(init_dir, f'matched_result_{name_string}.json'))
            perturbed_data = sort_ele_dict_by_priority(perturbed_data)
            for ele_type, items in perturbed_data.items():
                for i, tmp_items in enumerate(items):
                    # count mismatched items
                    stats.setdefault(ele_type, dict())
                    stats[ele_type].setdefault('all', 0)
                    stats[ele_type]['all'] += len(tmp_items)
                    stats[ele_type].setdefault('mismatched', 0)
                    mismatched_num = sum([1 for item in tmp_items if not item['result']])
                    stats[ele_type]['mismatched'] += mismatched_num
                    if mismatched_num > 0 and not tmp_items[0]['test_result']:
                        deobfuscated_code = FileUtils.read_file_as_string(
                            os.path.join(tmp_dir, f'{ele_type}_{i}', 'variant', f'deobfuscated_code_{name_string}.py')
                        )
                        if len(deobfuscated_code) == 0:
                            empty_code += 1
                            continue
                        dataset.setdefault(namespace, dict())
                        if deobfuscated_code not in [item['code_adapt'] for item in dataset[namespace].values()]:
                            mismatched_items = [{'node': item['node'], 'range': item['range']}
                                          for item in tmp_items if not item['result']]
                            obfuscate_list = sorted([(item['range'], 'INFILL') for item in mismatched_items],
                                                    key=lambda x: x[0][0], reverse=True)
                            dataset[namespace][f'{ele_type}_{i}'] = {
                                'items': mismatched_items,
                                'code_adapt': deobfuscated_code,
                                'code_infill': ObfuscateUtils.obfuscate_code(solution_code, obfuscate_list)
                            }
                            num_code += 1
                        else:
                            repetitive_code += 1
                    elif mismatched_num == 0:  # test not pass
                        syntax_match += 1
                        if not tmp_items[0]['test_result']:
                            logger.debug(f"{namespace}/{ele_type}/{i}")
    logger.info(stats)
    logger.info(f"Syntax match: {syntax_match}")
    logger.info(f"Dataset size: {num_code}")
    logger.info(f"Repetitive num: {repetitive_code}")
    logger.info(f"Empty code: {empty_code}")
    logger.info(f"Manual: {manual}")
    # FileUtils.dump_json(dataset, os.path.join(Globals.BENCHMARK_DIR, f'CtxBugGen-{data_model}.json'))

def sort_ele_dict_by_priority(ele_dict):
    priority_dict = {
        'parameters': 3,
        'return': 4,
        'string': 2,
        'number': 1,
        'boolean': 1,
        'other_const': 1,
        'operator': 1,
        'conditional': 4,
        'call': 4,
        'operation': 4,
        'context': 3,
        'identifier': 2,
        'library': 4
    }
    sorted_keys = sorted(ele_dict.keys(), key=lambda k: priority_dict.get(k, float('inf')))
    return OrderedDict((k, ele_dict[k]) for k in sorted_keys)

def main(args):
    data_model = args.model.split('-')[0]
    name_string = FileUtils.get_name_string(args)
    results = read_output_as_dict(name_string, data_model)
    test_results = run_test(name_string, results)

    find_syntax_conflicts(name_string, data_model, test_results)
    get_stats(name_string, data_model)

if __name__ == '__main__':
    arguments = RunUtils.init_args()
    main(arguments)