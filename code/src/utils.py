import argparse
import json
import logging
import os
import re

from globals import Globals

class LogUtils:
    @staticmethod
    def get_logger(f, level=logging.INFO, file_handler=None):
        logger = logging.getLogger(f)
        formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
        logger.setLevel(level)
        if file_handler:
            handler = logging.FileHandler(file_handler)
        else:
            handler = logging.StreamHandler()
        handler.setLevel(level)
        handler.setFormatter(formatter)
        logger.addHandler(handler)
        return logger

logger = LogUtils.get_logger(__name__, logging.DEBUG)


class FileUtils:
    @staticmethod
    def read_file_as_string(file_path):
        with open(file_path, 'r', encoding="utf-8") as f:
            res = f.read()
        return res

    @staticmethod
    def read_file_as_list(file_path):
        with open(file_path, 'r', encoding="utf-8") as f:
            lines = f.readlines()
        return [l.strip('\n') for l in lines]

    @staticmethod
    def read_ast_file(file_path):
        """
        Read an AST file parsed by GumTree.
        :param file_path: AST filename
        :return: a list of tuples with the format (LINE_NO, LINE_STR)
        """
        ast_line = FileUtils.read_file_as_string(file_path)
        # remove multiline strings in the code (may cause error when parsing)
        ast_line = re.sub(r'(string:\s).*?(\s\[\d+,\d+])',
                          r'\1[STRING]\2', ast_line, flags=re.DOTALL)
        # print(ast_line)
        ast_line = ast_line.split('\n')
        ast_new = []
        for line in ast_line:
            # match the beginning spaces
            pattern = r'^(\s*)(.*)'
            match = re.match(pattern, line)
            if match:
                beginning_spaces = match.group(1)
                rest_of_string = match.group(2)
                beginning_spaces = re.sub(r' {4}', '\t', beginning_spaces)  # replace 4 spaces with \t
                ast_new.append(beginning_spaces + rest_of_string)
            else:
                raise Exception('AST file parse error.')

        # add lineno before each line
        lines = []
        for i in range(len(ast_new)):
            lines.append((i, ast_new[i]))
        return lines

    @staticmethod
    def write_file(content, file_path):
        os.makedirs(os.path.dirname(file_path), exist_ok=True)
        with open(file_path, 'w', encoding='utf-8') as f:
            f.write(content)

    @staticmethod
    def load_json(file_path):
        with open(file_path, 'r', encoding='utf-8') as f:
            return json.load(f)

    @staticmethod
    def dump_json(data, file_path):
        os.makedirs(os.path.dirname(file_path), exist_ok=True)
        with open(file_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=4)

    @staticmethod
    def load_jsonl(file_path):
        data = []
        with open(file_path, 'r', encoding='utf-8') as f:
            for line in f:
                js = json.loads(line)
                data.append(js)
        return data

    @staticmethod
    def dump_jsonl(obj, file_path):
        os.makedirs(os.path.dirname(file_path), exist_ok=True)
        with open(file_path, 'w', encoding='utf-8') as f:
            for item in obj:
                f.write(json.dumps(item) + '\n')

    @staticmethod
    def read_output_as_dict(file_name):
        output_file_path = os.path.join(Globals.OUTPUT_DIR, f'{file_name}.jsonl')
        outputs = FileUtils.load_jsonl(output_file_path)
        output_dict = dict()
        for output in outputs:
            namespace = output['namespace']
            item = {k: v for k, v in output.items() if k != 'namespace'}
            output_dict[namespace] = item
        return output_dict

    @staticmethod
    def get_name_string(args):
        if hasattr(args, 'model'):
            return f"{args.prompt_name}_{args.model.replace('/', '_')}_temp{int(args.temperature * 10)}_{args.mode}"
        elif hasattr(args, 'test_model'):  # for evaluate.py (which has two models as arguments)
            return f"{args.prompt_name}_{args.test_model.replace('/', '_')}_temp{int(args.temperature * 10)}_{args.mode}"
        else:
            raise AttributeError(f'Arguments do not specify a model-related attribute.')

class DataUtils:
    @staticmethod
    def extract_imports(code):
        """
        Extract necessary imports for tests.
        """
        import_list = []
        lines = code.split('\n')
        for line in lines:
            if line.startswith('import') or line.startswith('from'):
                import_list.append(line)
        return import_list

    @staticmethod
    def extract_method_signature(method_name, method_description):
        """
        Extract the method signature from the method description.
        """
        desc_list = method_description.split('\n')
        for line in desc_list:
            method_def_prefix = "def " + method_name + '('
            if method_def_prefix in line:
                return ' ' * 4 + line.lstrip()
        # if method signature not found
        raise Exception(f"Method signature for {method_name} not found.")

    @staticmethod
    def extract_docstring(code):
        docstring_pattern = r'\"\"\"(.*?)\"\"\"'
        match = re.search(docstring_pattern, code, flags=re.DOTALL)
        if match is None:
            logger.debug("No docstring found.")
            return ''
        else:
            return match.group(1)

    @staticmethod
    def parse_docstring(docstring):
        """
        Extract input/output from docstring.
        """
        split_index = docstring.find('>>>')
        if split_index != -1:
            return '\n'.join([l.strip() for l in docstring[split_index:].splitlines()])
        else:
            logger.warning("No I/O example found in docstring.")
            return None

    @staticmethod
    def extract_description(method_desc, with_param=True, with_return=True):
        docstring = DataUtils.extract_docstring(method_desc)
        lines = []
        for line in docstring.splitlines():
            l = line.strip()
            if re.search(r'^>>>', l):
                break
            if not with_param and re.search(r'^:param', l) or \
                    not with_return and re.search(r'^:return', l) or \
                    len(l) == 0:
                continue
            lines.append(l)
        return '\n'.join(lines)

    @staticmethod
    def extract_oracle_method(code):
        oracle_method = ' ' * 4 + code
        # remove the decoration before method for parsing diff
        first_line = oracle_method.splitlines()[0]
        if '@' in first_line:
            oracle_method = '\n'.join(oracle_method.splitlines()[1:])
        oracle_method = DataUtils.format_code(oracle_method)
        return oracle_method

    @staticmethod
    def is_comment_in_quote(line: str, comment_pos: int) -> bool:
        before_comment = line[:comment_pos]
        single_quotes = len(re.findall(r"(?<!\\)'", before_comment))
        double_quotes = len(re.findall(r'(?<!\\)"', before_comment))
        return (single_quotes % 2 != 0) or (double_quotes % 2 != 0)

    @staticmethod
    def remove_all_comments(code):
        # remove empty lines (if '\n\n' exists, the multi-line comment removal will not work)
        new_lines = [line for line in code.splitlines() if line.strip() != '']
        code = '\n'.join(new_lines)
        # remove multiline comments
        # at the start of file
        multiline_comment_pattern = rf'^(\'\'\'(.*?)\'\'\'|\"\"\"(.*?)\"\"\")'
        code = re.sub(multiline_comment_pattern, '', code, flags=re.DOTALL)
        # at the start of new lines
        multiline_comment_pattern = rf'(?<=[^\\]\n)(\'\'\'(.*?)\'\'\'|\"\"\"(.*?)\"\"\")'
        code = re.sub(multiline_comment_pattern, '', code, flags=re.DOTALL)
        # at docstrings
        for space_num in [0, 4, 8]:
            multiline_comment_pattern = rf'(?<=:\n\s{{{space_num}}})(\'\'\'(.*?)\'\'\'|\"\"\"(.*?)\"\"\")'
            code = re.sub(multiline_comment_pattern, '', code, flags=re.DOTALL)
        # remove inline comments
        new_lines = []
        for line in code.splitlines():
            hash_positions = [i for i, char in enumerate(line) if char == '#']
            new_line = line
            for pos in hash_positions:
                if not DataUtils.is_comment_in_quote(line, pos):
                    new_line = line[:pos].rstrip()
                    break
            new_lines.append(new_line)
        # remove empty lines
        new_lines = [line for line in new_lines if line.strip() != '']
        return '\n'.join(new_lines)

    @staticmethod
    def format_code(code):
        code = DataUtils.remove_all_comments(code)
        # deal with line continuation
        code = re.sub(r'\\\n\s*', '', code)
        return code

    @staticmethod
    def format_code_with_positions(code):
        code = DataUtils.remove_all_comments(code)
        matches = list(re.finditer(r'\\\n\s*', code))

        new_code = []
        new_positions = []
        current_offset = 0
        last_pos = 0
        for match in matches:
            start, end = match.span()
            new_code.append(code[last_pos:start])
            new_pos = start - current_offset  # adjust the pos in the updated code
            new_positions.append((new_pos, match.group()))
            current_offset += (end - start)
            last_pos = end
        new_code.append(code[last_pos:])
        final_code = ''.join(new_code)
        # logger.debug(f"Positions: {new_positions}")
        return final_code, new_positions

    @staticmethod
    def is_dependent(method1, method2):
        d1 = method1['dependencies']['method_dependencies']
        d2 = method2['dependencies']['method_dependencies']
        # exchange the two comparisons to avoid wrong label
        if method1['method_name'] in d2:
            return -1
        elif method2['method_name'] in d1:
            return 1
        else:
            return 0

    @staticmethod
    def get_leading_spaces(string):
        return len(string) - len(string.lstrip())

    @staticmethod
    def extract_code_from_raw_output_classeval(raw_output, method_name):
        method_code_list = []
        is_this_method = False
        method_def_prefix = "def " + method_name + '('
        leading_space = -1
        body_leading_space = -1
        for i, line in enumerate(raw_output.splitlines()):
            if method_def_prefix in line:
                is_this_method = True
                leading_space = DataUtils.get_leading_spaces(line)
                if leading_space >= 4:
                    cut_space = leading_space - 4
                    method_code_list.append(line[cut_space:])
                else:
                    method_code_list.append(' ' * (4 - leading_space) + line)
            elif is_this_method:
                if (DataUtils.get_leading_spaces(line) > leading_space
                        or len(line) == 0 or all(char.isspace() for char in line)):
                    if (body_leading_space == -1
                            and len(line) != 0 and not all(char.isspace() for char in line)):
                        body_leading_space = DataUtils.get_leading_spaces(line)
                    if body_leading_space >= 8:
                        cut_space = body_leading_space - 8
                        method_code_list.append(line[cut_space:])
                    else:
                        method_code_list.append(' ' * (8 - body_leading_space) + line)
                else:
                    break
        method_code = '\n'.join(method_code_list)
        return method_code

    @staticmethod
    def replace_method_in_code(code, method_name, method_code):
        code_list = code.split('\n')
        method_code_list = method_code.split('\n')
        target_code_list = []
        method_def_prefix = "def " + method_name + '('
        leading_space = -1
        is_this_method = False
        for line in code_list:
            if method_def_prefix in line:
                is_this_method = True
                leading_space = DataUtils.get_leading_spaces(line)
            elif is_this_method:
                if (DataUtils.get_leading_spaces(line) > leading_space
                        or len(line) == 0 or all(char.isspace() for char in line)):
                    continue
                else:
                    is_this_method = False
                    for method_line in method_code_list:
                        target_code_list.append(method_line)
                    target_code_list.append('')  # add a blank line before next method
                    target_code_list.append(line)
            else:
                target_code_list.append(line)
        # when replacing the last method
        if is_this_method:
            for method_line in method_code_list:
                target_code_list.append(method_line)
        return '\n'.join(target_code_list)

    @staticmethod
    def extract_json_from_raw_output(raw_output):
        pattern = r'```(?:json)?\n(.*?)```'
        matches = re.findall(pattern, raw_output, re.DOTALL)
        if matches:
            json_str = matches[0].strip()
            try:
                return json.loads(json_str)
            except json.JSONDecodeError as e:
                logger.error(json_str)
                return [None]
                # raise ValueError(f"Extracted content is not valid JSON: {e}\nContent was: {json_str}.")
        else:
            raise Exception("No JSON content found in the raw output.")


class LangUtils:
    # Utils for language construct analysis
    @staticmethod
    def get_level(item):
        if re.match('^[\w *]+/[\w *]+$', item):
            item = item.split('/')[0]
        language_constructs = FileUtils.load_json(Globals.LANGUAGE_CONSTRUCTS_FILE)
        for level, constructs in language_constructs.items():
            for sub_construct in constructs.values():
                if item in sub_construct:
                    return level
        logger.error(f"No level found for `{item}` in the language construct dictionary.")
        return 'token'

    @staticmethod
    def get_subtype(item):
        if re.match('^[\w ]+/[\w ]+$', item):
            item = item.split('/')[0]
        language_constructs = FileUtils.load_json(Globals.LANGUAGE_CONSTRUCTS_FILE)
        for level, constructs in language_constructs.items():
            for sub_type, sub_construct in constructs.items():
                if item in sub_construct:
                    return sub_type
        raise NameError(f"Element {item} not found in the language construct dictionary.")


class RunUtils:
    @staticmethod
    def init_args():
        parser = argparse.ArgumentParser()
        parser.add_argument("--prompt_name", type=str, required=True)
        parser.add_argument("--model", type=str, required=True)
        parser.add_argument("--temperature", type=float, default=0)
        parser.add_argument("--repeat", type=int, default=1)
        parser.add_argument("--mode", type=str, default='api')
        parser.add_argument("--max_parallel", type=int, default=10)
        parser.add_argument("--get_prob", action='store_true')
        args = parser.parse_args()
        logger.info(f'Run command with args: {args}')
        return args
