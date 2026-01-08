import os


class Globals:
    ROOT_DIR = '/proj_root_dir'
    CODE_DIR = os.path.join(ROOT_DIR, 'code')
    BENCHMARK_DIR = os.path.join(ROOT_DIR, 'benchmark')

    # ==================== Config ====================
    CONFIG_DIR = os.path.join(CODE_DIR, 'config')
    API_KEY_FILE = os.path.join(CONFIG_DIR, 'api_keys.txt')

    # ==================== Data ====================
    CLASSEVAL_DATA_DIR = os.path.join(CODE_DIR, 'base_benchmark')
    CLASSEVAL_DATA_FILE = os.path.join(CLASSEVAL_DATA_DIR, 'ClassEval_data.json')
    LANGUAGE_CONSTRUCTS_FILE = os.path.join(CLASSEVAL_DATA_DIR, 'language_constructs.json')
    PERTURBED_DIR = os.path.join(CODE_DIR, 'perturbed')

    # ==================== Prompt ====================
    PROMPT_DIR = os.path.join(CODE_DIR, 'prompts')
    PROMPT_TEMPLATE_DIR = os.path.join(PROMPT_DIR, 'templates')
    SYSTEM_PROMPT_FILE = os.path.join(PROMPT_TEMPLATE_DIR, 'system_prompt.json')

    # ==================== Output ====================
    OUTPUT_DIR = os.path.join(CODE_DIR, 'output')
    TMP_OUTPUT_DIR = os.path.join(OUTPUT_DIR, 'tmp')

    # ==================== Test ====================
    TEST_DIR = os.path.join(CODE_DIR, 'test')

    TEST_DIR_CLASSEVAL = os.path.join(TEST_DIR, 'classeval')
    TMP_TEST_DIR_CLASSEVAL = os.path.join(TEST_DIR_CLASSEVAL, 'tmp')
    TEST_LOG_DIR_CLASSEVAL = os.path.join(TEST_DIR_CLASSEVAL, 'logs')
