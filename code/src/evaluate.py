import argparse
import logging
import os

from CtxBugGen.class_level_obfuscate import ObfuscateUtils
from CtxBugGen.syntax_match import SyntaxMatcher
from edits.parse_edits import EditParserRunner
from globals import Globals
from test import run_test, get_test_results
from utils import FileUtils, DataUtils, LogUtils

logger = LogUtils.get_logger(__name__, logging.DEBUG)

def read_output_as_dict(file_name, data_model, test_model, mode):
    """
    Extract the method code from LLM's raw output, deobfuscate it and organize it in dictionary format.
    """
    mode2prefix = {
        'adapt': 'CtxBugs',
        'infill': 'NoCtxBugs',
        'debug': 'IsoBugs'
    }
    output_file_path = os.path.join(Globals.OUTPUT_DIR, mode2prefix[mode], f'model-t_{test_model}',
                                    f'{file_name}.jsonl')
    outputs = FileUtils.load_jsonl(output_file_path)
    output_dict = dict()
    for output in outputs:
        parts = output['namespace'].split('/')
        if len(parts) != 4:
            task_id, method_name = parts[0], parts[1]
            ele_type = '_'.join(parts[2:-1])
            i = parts[-1]
        else:
            task_id, method_name, ele_type, i = output['namespace'].split('/')
        tmp_dir = os.path.join(Globals.PERTURBED_DIR, str(data_model), str(task_id), str(method_name),
                               f'{ele_type}_{i}', 'class', str(file_name.split('-')[0]))
        deobfuscate_map = FileUtils.load_json(os.path.join(tmp_dir, 'deobfuscate_map.json'))
        output_dict.setdefault(task_id, dict())
        output_dict[task_id].setdefault(method_name, dict())
        output_dict[task_id][method_name].setdefault(ele_type, [])
        # LLMs may rename the original method to obfuscated ones
        obfuscated_method_cnt = 0
        for k in deobfuscate_map.keys():
            if k.startswith('method'):
                obfuscated_method_cnt += 1
        raw_output = output['results'][0].replace(f'method_{obfuscated_method_cnt}', method_name)
        changed_code = DataUtils.extract_code_from_raw_output_classeval(raw_output, method_name)
        formatted_changed_code = DataUtils.format_code(changed_code)
        FileUtils.write_file(formatted_changed_code, os.path.join(tmp_dir, str(file_name), f'changed_code_{file_name}.py'))
        formatted_changed_code = ObfuscateUtils.deobfuscate(formatted_changed_code, deobfuscate_map)
        FileUtils.write_file(formatted_changed_code, os.path.join(tmp_dir, str(file_name), f'deobfuscated_code_{file_name}.py'))
        output_dict[task_id][method_name][ele_type].append(formatted_changed_code)
    return output_dict


def evaluate(name_string, data_model, results, test_results, is_debug=False):
    CtxBugGen = FileUtils.load_json(os.path.join(Globals.BENCHMARK_DIR, f"CtxBugGen-{data_model}.json"))

    test_result_dict = dict()
    syntax_result_dict = dict()
    for namespace, task_item in CtxBugGen.items():
        task_id, method_name = namespace.split('/')
        tmp_dir = os.path.join(Globals.PERTURBED_DIR, str(data_model), str(task_id), str(method_name))
        solution_code_path = os.path.join(Globals.PERTURBED_DIR, 'initial',
                                          str(task_id), str(method_name), 'solution_code.py')
        solution_code = FileUtils.read_file_as_string(solution_code_path)

        ele_cnt = dict()
        for ele_key, data_item in CtxBugGen[namespace].items():
            logger.debug(f"Visiting {namespace}/{ele_key}")
            if is_debug and 'code_debug' not in data_item:
                continue
            parts = ele_key.split('_')
            # other const named other_const_N
            ele_type = '_'.join(parts[:-1])

            ele_cnt.setdefault(ele_type, 0)
            # initialize the result dict
            test_result_dict.setdefault(ele_type, {
                'all': {'num': 0, 'inst': []},
                'fail': {'num': 0, 'inst': []}
            })
            test_result_dict[ele_type]['all']['num'] += 1
            test_result_dict[ele_type]['all']['inst'].append(f'{namespace}/{ele_key}')

            syntax_result_dict.setdefault(ele_type, {
                'all': {'num': 0, 'inst': []},
                'fail': {'num': 0, 'inst': []}
            })
            syntax_result_dict[ele_type]['all']['num'] += len(data_item['items'])
            syntax_result_dict[ele_type]['all']['inst'].append(f'{namespace}/{ele_key}')  # only task level instances

            idx = ele_cnt[ele_type]
            changed_code = results[task_id][method_name][ele_type][idx]
            tmp_test_result = get_test_results(test_results[task_id][method_name][ele_type][idx]['iter_0'])
            if tmp_test_result is False:
                test_result_dict[ele_type]['fail']['num'] += 1
                test_result_dict[ele_type]['fail']['inst'].append(f'{namespace}/{ele_key}')

            # calculate csc resolution num
            task_dir = os.path.join(tmp_dir, ele_key, 'class', str(name_string.split('-')[0]))
            parse_dir = os.path.join(task_dir, str(name_string))
            parser = EditParserRunner(solution_code, changed_code, parse_dir).run_gumtree_diff('goal')
            matcher = SyntaxMatcher(parser)
            edit_trees = FileUtils.load_json(os.path.join(parse_dir, 'edit_trees_goal.json'))
            for item in matcher.annotate(data_item['items'], edit_trees):
                if item['result'] is False:
                    syntax_result_dict[ele_type]['fail']['num'] += 1
                    syntax_result_dict[ele_type]['fail']['inst'].append(f"{namespace}/{ele_key}: {item['node']}")

            ele_cnt[ele_type] += 1
    for d in [test_result_dict, syntax_result_dict]:
        all_num = sum([item['all']['num'] for item in d.values()])
        failed_num = sum([item['fail']['num'] for item in d.values()])
        d['all'] = all_num
        d['fail'] = failed_num
    return test_result_dict, syntax_result_dict

def run_evaluation(args, data_model, mode, is_debug=False):
    args.prompt_name = f"{mode}-{data_model}"
    name_string = FileUtils.get_name_string(args)
    results = read_output_as_dict(name_string, data_model, args.test_model.split('-')[0], mode)
    test_results = run_test(name_string, results)
    return evaluate(name_string, data_model, results, test_results, is_debug)

def main(args):
    data_model = args.data_model.split('-')[0]
    # gen_model = f"{args.model.replace('/', '_')}_temp{int(args.temperature * 10)}_{args.mode}"
    adapt_test_result_dict, adapt_syntax_result_dict = run_evaluation(args, data_model, "adapt")

    logger.info(f"Pass@1-All: {(adapt_test_result_dict['all'] - adapt_test_result_dict['fail']) / adapt_test_result_dict['all']:.4f} "
                f"Syntax-All: {(adapt_syntax_result_dict['all'] - adapt_syntax_result_dict['fail']) / adapt_syntax_result_dict['all']:.4f}")
    summarize(adapt_test_result_dict, adapt_syntax_result_dict)

    test_output_path = os.path.join(Globals.TEST_DIR, f"test-{data_model}-{args.test_model.split('-')[0]}.json")
    syntax_output_path = os.path.join(Globals.TEST_DIR, f"syntax-{data_model}-{args.test_model.split('-')[0]}.json")
    FileUtils.dump_json(adapt_test_result_dict, test_output_path)
    FileUtils.dump_json(adapt_syntax_result_dict, syntax_output_path)
    # infill_test_result_dict, infill_syntax_result_dict = run_evaluation(args, data_model, "infill")
    # debug_test_result_dict, debug_syntax_result_dict = run_evaluation(args, data_model, "debug", True)
    #
    # compare(adapt_test_result_dict, adapt_syntax_result_dict,
    #         infill_test_result_dict, infill_syntax_result_dict)
    #
    # compare(adapt_test_result_dict, adapt_syntax_result_dict,
    #         debug_test_result_dict, debug_syntax_result_dict)


def remove_non_exist(r1, r2):
    delta_all, delta_fail = 0, 0
    for ele_type, ele_dict in r2.items():
        if ele_type in ['all', 'fail']:
            continue
        delta_all += r1[ele_type]['all']['num'] - ele_dict['all']['num']
        delta_inst = set(r1[ele_type]['all']['inst']) - set(ele_dict['all']['inst'])

        n_fail_old = r1[ele_type]['fail']['num']

        fail_inst_new = []
        for inst in r1[ele_type]['fail']['inst']:
            should_delete = False
            for d_inst in delta_inst:
                if inst.startswith(d_inst):
                    should_delete = True
            if not should_delete:
                fail_inst_new.append(inst)
        n_fail_new = len(fail_inst_new)
        delta_fail += n_fail_old - n_fail_new

        r1[ele_type]['all']['num'] = ele_dict['all']['num']
        r1[ele_type]['all']['inst'] = ele_dict['all']['inst']
        r1[ele_type]['fail']['num'] = n_fail_new
        r1[ele_type]['fail']['inst'] = sorted(fail_inst_new)

    r1['all'] = r1['all'] - delta_all
    r1['fail'] = r1['fail'] - delta_fail
    return r1, r2

def summarize(tr, sr):
    category_cnt = {
        'interface': [0, 0, 0, 0],
        'functional': [0, 0, 0, 0],
        'identifier': [0, 0, 0, 0],
        'dependency': [0, 0, 0, 0]
    }
    type2cat = {
        'parameters': 'interface',
        'return': 'interface',
        'string': 'functional',
        'number': 'functional',
        'boolean': 'functional',
        'other_const': 'functional',
        'operator': 'functional',
        'conditional': 'functional',
        'call': 'functional',
        'operation': 'functional',
        'context': 'identifier',  # include attributes and methods
        'identifier': 'identifier',
        'library': 'dependency'
    }
    for ele_type in tr.keys():
        if ele_type in ['all', 'fail']:
            continue
        category_cnt[type2cat[ele_type]][0] += tr[ele_type]['all']['num']
        category_cnt[type2cat[ele_type]][1] += tr[ele_type]['fail']['num']
        category_cnt[type2cat[ele_type]][2] += sr[ele_type]['all']['num']
        category_cnt[type2cat[ele_type]][3] += sr[ele_type]['fail']['num']
        # logger.info(f"{ele_type}: {sr[ele_type]['all']['num']} {sr[ele_type]['fail']['num']}")
    for cat, cnt in category_cnt.items():
        logger.info(f"{cat}: pass@1 ({cnt[0]}): {(cnt[0]-cnt[1])/cnt[0]:.4f}, rr ({cnt[2]}): {(cnt[2]-cnt[3])/cnt[2]:.4f}")

def compare(tr1, sr1, tr2, sr2):
    tr1, tr2 = remove_non_exist(tr1, tr2)
    sr1, sr2 = remove_non_exist(sr1, sr2)

    logger.info(f"\nPass@1-All: {tr1['all']} vs {tr2['all']}\n"
                f"Setting-1: {(tr1['all'] - tr1['fail']) / tr1['all']:.4f} vs "
                f"Setting-2: {(tr2['all'] - tr2['fail']) / tr2['all']:.4f}\n"
                f"Syntax-All: {sr1['all']} vs {sr2['all']}\n"
                f"Setting-1: {(sr1['all'] - sr1['fail']) / sr1['all']:.4f} vs"
                f"Setting-2: {(sr2['all'] - sr2['fail']) / sr2['all']:.4f}\n"
                )
    summarize(tr1, sr1)
    summarize(tr2, sr2)
    for ele_type in tr1.keys():
        if ele_type in ['all', 'fail']:
            continue
        logger.info(f"\nPass@1-{ele_type}: {tr1[ele_type]['all']['num']}\n"
                    f"Setting-1: {(tr1[ele_type]['all']['num'] - tr1[ele_type]['fail']['num']) / tr1[ele_type]['all']['num']:.4f} vs "
                    f"Setting-2: {(tr2[ele_type]['all']['num'] - tr2[ele_type]['fail']['num']) / tr2[ele_type]['all']['num']:.4f}\n"
                    f"\nSyntax-{ele_type}: {sr1[ele_type]['all']['num']}\n"
                    f"Setting-1: {(sr1[ele_type]['all']['num'] - sr1[ele_type]['fail']['num']) / sr1[ele_type]['all']['num']:.4f} vs "
                    f"Setting-2: {(sr2[ele_type]['all']['num'] - sr2[ele_type]['fail']['num']) / sr2[ele_type]['all']['num']:.4f}"
                    )

def init_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("--prompt_name", type=str, default='eval')
    parser.add_argument("--data_model", type=str, required=True)
    parser.add_argument("--test_model", type=str, required=True)
    parser.add_argument("--temperature", type=float, default=0)
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--mode", type=str, default='api')
    args = parser.parse_args()
    logger.info(f'Run command with args: {args}')
    return args

if __name__ == '__main__':
    arguments = init_args()
    main(arguments)
