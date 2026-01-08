import copy
import logging
import os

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
        debug_dir = os.path.join(Globals.PERTURBED_DIR, str(data_model), str(task_id), str(method_name),
                                 f'{ele_type}_{i}', 'class', 'debug')
        output_dict.setdefault(task_id, dict())
        output_dict[task_id].setdefault(method_name, dict())
        output_dict[task_id][method_name].setdefault(ele_type, [])
        raw_output = output['results'][0]
        changed_code = DataUtils.extract_code_from_raw_output_classeval(raw_output, method_name)
        formatted_changed_code = DataUtils.format_code(changed_code)
        FileUtils.write_file(formatted_changed_code, os.path.join(debug_dir, f'deobfuscated_code_{file_name}.py'))
        output_dict[task_id][method_name][ele_type].append(formatted_changed_code)
    return output_dict

def find_syntax_conflicts(data_model, results, test_results):
    benchmark_path = os.path.join(Globals.BENCHMARK_DIR, f'CtxBugGen-{data_model}.json')
    CtxBugGen = FileUtils.load_json(benchmark_path)
    data_cnt = 0
    empty_code = 0
    for namespace, task_item in CtxBugGen.items():
        task_id, method_name = namespace.split('/')
        tmp_dir = os.path.join(Globals.PERTURBED_DIR, str(data_model), str(task_id), str(method_name))
        solution_code_path = os.path.join(Globals.PERTURBED_DIR, 'initial', str(task_id), str(method_name), 'solution_code.py')
        solution_code = FileUtils.read_file_as_string(solution_code_path)

        ele_cnt = dict()
        for ele_key, data_item in CtxBugGen[namespace].items():

            if 'code_debug' in data_item:
                del data_item['code_debug']

            logger.debug(f"Visiting {namespace}/{ele_key}")
            parts = ele_key.split('_')
            # other const named other_const_N
            ele_type = '_'.join(parts[:-1])
            ele_cnt.setdefault(ele_type, 0)

            idx = ele_cnt[ele_type]
            changed_code = results[task_id][method_name][ele_type][idx]
            tmp_test_result = get_test_results(test_results[task_id][method_name][ele_type][idx]['iter_0'])
            if tmp_test_result:
                continue

            debug_dir = os.path.join(tmp_dir, ele_key, 'class', 'debug')
            parser = EditParserRunner(solution_code, changed_code, debug_dir).run_gumtree_diff('goal')
            matcher = SyntaxMatcher(parser)
            edit_trees = FileUtils.load_json(os.path.join(debug_dir, 'edit_trees_goal.json'))
            label = True  # determine if all correct
            items_copy = copy.deepcopy(data_item['items'])
            for item in matcher.annotate(items_copy, edit_trees):
                if not item['result']:
                    label = False
            if label:
                continue
            if changed_code == '' or len(changed_code.splitlines()) == 1:
                empty_code += 1
                continue
            data_item['code_debug'] = changed_code
            data_cnt += 1
            ele_cnt[ele_type] += 1
    logger.info(data_cnt)
    FileUtils.dump_json(CtxBugGen, benchmark_path)

def main(args):
    data_model = args.model.split('-')[0]
    name_string = FileUtils.get_name_string(args)
    results = read_output_as_dict(name_string, data_model)
    test_results = run_test(name_string, results)
    find_syntax_conflicts(data_model, results, test_results)


if __name__ == '__main__':
    arguments = RunUtils.init_args()
    main(arguments)

