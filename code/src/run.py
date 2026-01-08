import argparse
from concurrent.futures import as_completed, ProcessPoolExecutor
import json
import logging
import os
from tqdm import tqdm

from globals import Globals
from llm import LLM
# from local_llm_with_vllm import VLLM
from utils import FileUtils, LogUtils

logger = LogUtils.get_logger(__name__, logging.INFO)

class Runner:
    def __init__(self, args):
        prompt_path = os.path.join(Globals.PROMPT_DIR, args.prompt_name + '.jsonl')
        self.prompts = FileUtils.load_jsonl(prompt_path)
        self.model = args.model
        self.temperature = args.temperature
        self.repeat = args.repeat
        self.url, self.api_keys = self.get_api_keys(args.max_parallel)
        self.mode = args.mode
        self.name_string = FileUtils.get_name_string(args)
        self.get_prob = args.get_prob

    def get_api_keys(self, max_parallel):
        if self.model in ["gpt-4o"]:
            url = "http://localhost:1234/v1"
            api_keys = FileUtils.read_file_as_list(Globals.API_KEY_FILE)[:max_parallel]
        else:  # run locally
            url = "http://localhost:1234/v1"
            api_keys = ['example_api_key']
        return url, api_keys

    def run_task(self, idx, prompts):
        os.makedirs(Globals.TMP_OUTPUT_DIR, exist_ok=True)
        tmp_output_path = os.path.join(Globals.TMP_OUTPUT_DIR, self.name_string + f"_{idx}.jsonl")
        api_key = self.api_keys[idx]
        if os.path.exists(tmp_output_path):
            results = FileUtils.load_jsonl(tmp_output_path)
            finished = [r['namespace'] for r in results]
            output_file_handler = open(tmp_output_path, 'a')
        else:
            finished = []
            output_file_handler = open(tmp_output_path, 'w')
        logger.info(f'Worker {idx} starts, finished {len(finished)}/{len(prompts)}.')
        task_to_do = []
        for prompt_line in prompts:
            if prompt_line['namespace'] not in finished:
                task_to_do.append(prompt_line)
        # load model
        if self.mode == 'api':
            llm = LLM(self.model, self.url, api_key, self.temperature)
            for prompt_line in tqdm(prompts, total=len(prompts), desc=f'Worker {idx}'):
                namespace = prompt_line['namespace']
                prompt = prompt_line['prompt']
                if namespace in finished:
                    continue
                results = []
                top_probs_list = []
                logger.info(f"Looking into {namespace}...")
                for turn_id in range(self.repeat):
                    result, top_probs = self.run_prompts_api(llm, prompt)
                    results.append(result)
                    if self.get_prob:
                        top_probs_list.append(top_probs)
                # torch.cuda.empty_cache()
                output_file_handler.write(
                    json.dumps({
                        'namespace': namespace,
                        'results': results,
                        'top_probs': top_probs_list
                    }) + '\n'
                )
                output_file_handler.flush()
        elif self.mode == 'vllm':
            llm = VLLM(self.model, self.temperature, self.repeat, 2,8)
            llm.batch_inference(task_to_do, output_file_handler)
        else:
            raise NotImplementedError

    def run_prompts_api(self, llm, prompt):
         # simply run prompts
        messages = [
            {"role": "system", "content": prompt['system_prompt']},
            {"role": "user", "content": prompt['instruction_prompt']}
        ]
        output, top_probs = llm.send_request(messages)
        return output, top_probs

    def run(self):
        num_of_apis = len(self.api_keys)
        if num_of_apis > 1:
            batch_len = len(self.prompts) // num_of_apis
            task_items = []
            for api_idx in range(num_of_apis):
                start_line_no = api_idx * batch_len
                end_line_no = (api_idx + 1) * batch_len
                if api_idx == num_of_apis - 1:
                    prompt_list = self.prompts[start_line_no:]  # include the last case
                else:
                    prompt_list = self.prompts[start_line_no:end_line_no]
                task_item = api_idx, prompt_list
                task_items.append(task_item)

            with ProcessPoolExecutor(max_workers=num_of_apis) as executor:
                futures = {executor.submit(self.run_task, api_idx, prompts) for api_idx, prompts in task_items}
                for future in tqdm(as_completed(futures), total=len(futures)):
                    future.result()
        else:
            self.run_task(0, self.prompts)

    def merge_results(self):
        merged = []
        for fname in os.listdir(Globals.TMP_OUTPUT_DIR):
            fpath = os.path.join(Globals.TMP_OUTPUT_DIR, fname)
            if os.path.isfile(fpath) and fname.startswith(self.name_string):
                content = FileUtils.load_jsonl(fpath)
                merged.extend(content)
        # sort output by namespace
        merged = sorted(merged, key=lambda k: k['namespace'])
        output_path = os.path.join(Globals.OUTPUT_DIR, f"{self.name_string}.jsonl")
        FileUtils.dump_jsonl(merged, output_path)
        logger.info(f"Saved {len(merged)} merged results.")

    def tear_down(self):
        for item in os.listdir(Globals.TMP_OUTPUT_DIR):
            if item.startswith(self.name_string):
                os.remove(os.path.join(Globals.TMP_OUTPUT_DIR, item))

def main(args):
    runner = Runner(args)
    runner.run()
    runner.merge_results()
    runner.tear_down()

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

if __name__ == '__main__':
    arguments = init_args()
    main(arguments)
