from func_timeout import func_set_timeout
from func_timeout.exceptions import FunctionTimedOut
import importlib
import logging
import numpy as np
import os
import shutil
import sys
import time
import unittest

from globals import Globals
from utils import FileUtils, DataUtils, LogUtils

logger = LogUtils.get_logger(__name__, logging.INFO)
logger.propagate = False

class Test:
    def __init__(self):
        pass

    @staticmethod
    @func_set_timeout(5)  # set timeout to 5 seconds
    def run_unit_test(module_name, class_name):
        sys.path.append(Globals.TMP_TEST_DIR_CLASSEVAL)
        test_module = importlib.import_module(module_name)  # dynamically import the module specified by module_name
        importlib.reload(test_module)
        test_class = getattr(test_module, class_name)
        with open(Globals.TEST_LOG_DIR_CLASSEVAL, 'w', encoding='utf-8') as f:
            os.chdir(Globals.TMP_TEST_DIR_CLASSEVAL)
            # load the test cases from the test method specified by test_method in the dynamically imported module
            test_suite = unittest.TestLoader().loadTestsFromTestCase(test_class)
            # runs the loaded test suite and write the test result to the log file
            test_result = unittest.TextTestRunner(stream=f).run(test_suite)
            os.chdir(os.path.abspath(os.path.dirname(__file__)))
        return test_result

    def get_unit_test_results(self, test_num, test_module_prefix, test_class_name):
        unit_test_results = {}
        for i in range(test_num):
            logger.info(f"Testing {test_module_prefix} (index {i}).")
            test_module_name = f"{test_module_prefix}_{i}"
            iteration_name = f'iter_{i}'
            res_item = {}
            try:
                res = self.run_unit_test(test_module_name, test_class_name)
                res_item['compilation'] = 'success'
                res_item['errors'] = self.get_error_log(res.errors)
                res_item['failures'] = self.get_error_log(res.failures)
                res_item['total_run'] = res.testsRun
            except Exception as e:
                print(e)
                res_item['compilation'] = str(e)
                res_item['errors'] = {}
                res_item['failures'] = {}
                res_item['total_run'] = 0
            # catch the timeout exception
            except FunctionTimedOut as timeout:
                print(timeout)
                res_item['compilation'] = 'success'
                res_item['errors'] = {'TimeoutError': {}}
                res_item['failures'] = {}
                res_item['total_run'] = 0
            unit_test_results[iteration_name] = res_item
        return unit_test_results

    def pipeline(self, output_dict):
        self.tear_down()
        data = FileUtils.load_json(Globals.CLASSEVAL_DATA_FILE)
        test_results = {}
        for task in data:
            task_id = task['task_id']
            solution_code = task['solution_code']
            if task_id not in output_dict:
                continue
            for method in task['methods_info']:
                method_name = method['method_name']
                test_code = '\n'.join(DataUtils.extract_imports(task['test'])) + '\n\n'
                test_code += method['test_code']
                if method_name not in output_dict[task_id]:
                    continue
                for ele_type in output_dict[task_id][method_name]:
                    outputs = output_dict[task_id][method_name][ele_type]
                    for i, output in enumerate(outputs):
                        test_num = 0
                        # write .py files for test
                        class_code = DataUtils.replace_method_in_code(solution_code, method_name, output)
                        content = class_code + "\n\n" + test_code
                        tmp_test_file_path = os.path.join(Globals.TMP_TEST_DIR_CLASSEVAL,
                                                          f"{task_id}_{method_name}_{ele_type}_{i}_{test_num}.py")
                        FileUtils.write_file(content, tmp_test_file_path)
                        time.sleep(0.5)
                        test_num += 1
                        # run unit tests
                        test_module_prefix = f"{task_id}_{method_name}_{ele_type}_{i}"
                        test_results.setdefault(task_id, dict())
                        test_results[task_id].setdefault(method_name, dict())
                        test_results[task_id][method_name].setdefault(ele_type, [])
                        test_results[task_id][method_name][ele_type].append(
                            self.get_unit_test_results(test_num, test_module_prefix, method['test_class'])
                        )
        return test_results

    @staticmethod
    def tear_down():
        if not os.path.exists(Globals.TMP_TEST_DIR_CLASSEVAL):
            return
        for item in os.listdir(Globals.TMP_TEST_DIR_CLASSEVAL):
            file_path = os.path.join(Globals.TMP_TEST_DIR_CLASSEVAL, item)
            if "__pycache__" not in file_path:
                if os.path.isdir(file_path):
                    shutil.rmtree(file_path)
                else:
                    os.remove(file_path)

    @staticmethod
    def get_error_log(failed_tests):
        error_dict = {}
        for failed_test in failed_tests:
            test_id, stacktrace = failed_test
            current_test_name = str(test_id).split(' ')[0]
            stacks = stacktrace.split('\n')
            error_output = ''
            error_line_no = -1
            for line_no, stack in enumerate(stacks):
                # get the line with 'XXXError:'
                if 'Error:' in stack:
                    error_output = stack
                    error_line_no = line_no
                    break
            # error_output = stacktrace.split('\n')[-2]  # get the last line of the stacktrace
            error_type, _ = error_output.split('Error:')
            error_type += 'Error'
            error_msg = '\n'.join(stacks[error_line_no:])
            if error_type not in error_dict:
                error_dict[error_type] = {}
            error_dict[error_type][current_test_name] = error_msg
        return error_dict

    @staticmethod
    def evaluate_method_test_outputs(result_dict, test_names):
        results = {}
        results['Success'] = 0
        results['Partial'] = 0
        results['Failed'] = 0
        results['TimeoutError'] = 0
        results['CompilationError'] = 0
        results['Error'] = {}
        results['Failure'] = {}
        results['Passed'] = 0
        for _, single_result in result_dict.items():
            error_num = sum([len(v) for _, v in single_result['errors'].items()])
            failure_num = sum([len(v) for _, v in single_result['failures'].items()])
            if single_result['total_run'] == 0:
                if single_result['compilation'] != 'success':
                    results['CompilationError'] += 1
                else:
                    results['TimeoutError'] += 1
            else:
                passed = {}
                for test_name in test_names:
                    passed[test_name] = True
                if error_num + failure_num == 0:  # success
                    results['Success'] += 1
                else:  # failed tests
                    for error_type in single_result['errors']:
                        for error_test_name in single_result['errors'][error_type]:
                            results['Error'].setdefault(error_type, 0)
                            results['Error'][error_type] += 1
                            passed[error_test_name] = False
                    for error_type in single_result['failures']:
                        for error_test_name in single_result['failures'][error_type]:
                            results['Failure'].setdefault(error_type, 0)
                            results['Failure'][error_type] += 1
                            passed[error_test_name] = False
                    if sum(passed.values()) > 0:
                        results['Partial'] += 1
                    else:
                        results['Failed'] += 1
                results['Passed'] += sum(passed.values())
        return results

    @staticmethod
    def get_test_names():
        data = FileUtils.load_json(Globals.CLASSEVAL_DATA_FILE)
        test_names = {}
        for task in data:
            task_id = task['task_id']
            test_names[task_id] = {}
            for method in task['methods_info']:
                test_code = method['test_code']
                test_codeline = test_code.split('\n')
                # extract all test method names for test_codeline
                test_names[task_id][method['method_name']] = []
                for line in test_codeline:
                    line = line.strip()
                    if line.startswith('def test_'):
                        test_names[task_id][method['method_name']].append(line[4:].split('(')[0])
        return test_names

    def evaluate_test_results(self, test_results, k):
        pass_at_k_list = []
        test_names = self.get_test_names()
        pass_at_k = 0
        overview = {'num_fail': 0, 'num_partial': 0, 'num_pass': 0, 'num_total': 0}
        errors = {'Error': {}, 'Failure': {}, 'TimeoutError': 0, 'CompilationError': 0}
        method_num = 0
        for task_id in test_results:
            for method_name in test_results[task_id]:
                for ele_type in test_results[task_id][method_name]:
                    results = test_results[task_id][method_name][ele_type]
                    for idx in range(len(results)):
                        total_tmp = len(results[idx])
                        method_test_names = test_names[task_id][method_name]
                        method_test_results = self.evaluate_method_test_outputs(results[idx], method_test_names)
                        pass_tmp = method_test_results['Success']
                        overview['num_total'] += total_tmp
                        overview['num_pass'] += method_test_results['Success']
                        overview['num_partial'] += method_test_results['Partial']
                        overview['num_fail'] += method_test_results['Failed']
                        for error_type, error_num in method_test_results['Error'].items():
                            errors['Error'].setdefault(error_type, 0)
                            errors['Error'][error_type] += error_num
                        for error_type, error_num in method_test_results['Failure'].items():
                            errors['Failure'].setdefault(error_type, 0)
                            errors['Failure'][error_type] += error_num
                        errors['TimeoutError'] += method_test_results['TimeoutError']
                        errors['CompilationError'] += method_test_results['CompilationError']
                        pass_at_k_tmp = self.pass_at_k(total_tmp, pass_tmp, k)  # if total_tmp != 0 else 0
                        pass_at_k_list.append([method_name, pass_at_k_tmp])
                        pass_at_k += pass_at_k_tmp
                        method_num += 1
        pass_at_k = pass_at_k / method_num
        return pass_at_k, overview, errors

    @staticmethod
    def pass_at_k(n, c, k):
        if n - c < k:
            return 1.0
        return 1.0 - np.prod(1.0 - k / np.arange(n - c + 1, n + 1))

def get_test_results(results):
    if results['total_run'] == 0 or \
            len(results['errors']) + len(results['failures']) > 0:
        return False
    else:
        return True

def run_test(name_string, results):
    test_output_path = os.path.join(Globals.TEST_DIR_CLASSEVAL, f"test_output_{name_string}.json")
    test = Test()
    if os.path.exists(test_output_path):
        test_results = FileUtils.load_json(test_output_path)
    else:
        logger.info('Running test...')
        test_results = test.pipeline(results)
        FileUtils.dump_json(test_results, test_output_path)
    pass_at_1, overview, errors = test.evaluate_test_results(test_results, 1)
    logger.info(f"pass@1:\n{pass_at_1}")
    logger.info(f"overview:\n{overview}")
    logger.info(f"errors:\n{errors}")
    return test_results