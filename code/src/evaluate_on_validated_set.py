import copy
import logging
import os
import pandas as pd

from globals import Globals
from utils import FileUtils, LogUtils

logger = LogUtils.get_logger(__name__, logging.INFO)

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

def get_validated_results(data, ns_list, test_dict, syntax_dict):
    """
    Calculate Pass@1 and RR given a series of CtxBug namespaces
    """
    category_cnt = {
        'interface': [0, 0, 0, 0],
        'functional': [0, 0, 0, 0],
        'identifier': [0, 0, 0, 0],
        'dependency': [0, 0, 0, 0]
    }

    for ns in ns_list:
        parts = ns.split('/')
        case = '/'.join(parts[:-1])
        ele_type = '_'.join(parts[-1].split('_')[:-1])  # perturbed element type and index, e.g., string
        category = type2cat[ele_type]  # CtxBug category, e.g., interface

        # calculate test results
        if ns in test_dict[ele_type]['all']['inst']:
            category_cnt[category][0] += 1
        if ns in test_dict[ele_type]['fail']['inst']:
            category_cnt[category][1] += 1

            # calculate syntax results
        bug_num = len(data[case][parts[-1]]['items'])
        unresolved_num = 0
        for inst in syntax_dict[ele_type]['fail']['inst']:
            if inst.startswith(ns):
                unresolved_num += 1
        category_cnt[category][2] += bug_num
        category_cnt[category][3] += unresolved_num
        # logger.info(f"{ns}-syntax: {unresolved_num}/{bug_num}")
    return category_cnt

def main():
    # get validated samples
    manual_path = os.path.join(Globals.ROOT_DIR, 'manual_annotation', '3.5+4.1_benchmark_validation', 'CtxBug.xlsx')
    manual_df = pd.read_excel(manual_path)[['data_model', 'namespace', 'is_locally_correct', 'at_intended_location']]
    model_list = ['gpt-4o', 'deepseek-v3-250324', 'qwen3-coder-plus', 'kimi-k2-250711']

    category_cnt = {
        'interface': [0, 0, 0, 0],
        'functional': [0, 0, 0, 0],
        'identifier': [0, 0, 0, 0],
        'dependency': [0, 0, 0, 0]
    }

    model_results = {
        model: copy.deepcopy(category_cnt)
        for model in model_list
    }

    for data_model in model_list:
        # read CtxBugGen data for bug number for each bug type
        data = FileUtils.load_json(os.path.join(Globals.BENCHMARK_DIR, f"CtxBugGen-{data_model.split('-')[0]}.json"))
        subset = manual_df[(manual_df['data_model'] == data_model) &
                           (manual_df['is_locally_correct'] == 1) &
                           (manual_df['at_intended_location'] == 1)]
        for gen_model in model_list:
            namespace_list = subset['namespace'].tolist()
            # read test and syntax results
            test_result_path = os.path.join(Globals.TEST_DIR, f"test-{data_model.split('-')[0]}-{gen_model.split('-')[0]}.json")
            syntax_result_path = os.path.join(Globals.TEST_DIR, f"syntax-{data_model.split('-')[0]}-{gen_model.split('-')[0]}.json")
            test_results = FileUtils.load_json(test_result_path)
            syntax_results = FileUtils.load_json(syntax_result_path)
            result_dict = get_validated_results(data, namespace_list, test_results, syntax_results)
            logger.info(result_dict)

            for cat, cnt in result_dict.items():
                for i in range(len(cnt)):
                    model_results[gen_model][cat][i] += cnt[i]
        for model, v in model_results.items():
            logger.info(f'Model: {model}')
            aver_cnt = [0, 0, 0, 0]
            for cat, cnt in v.items():
                logger.info(f'{cat} - Pass@1: {100 - cnt[1]/cnt[0]*100:.2f}, RR: {100 - cnt[3]/cnt[2]*100:.2f}')
                for i in range(len(cnt)):
                    aver_cnt[i] += cnt[i]
            logger.info(f'Average - Pass@1: {100 - aver_cnt[1]/aver_cnt[0] * 100:.2f}, RR: {100 - aver_cnt[3]/aver_cnt[2] * 100:.2f}')
        logger.info(model_results)


if __name__ == '__main__':
    main()
