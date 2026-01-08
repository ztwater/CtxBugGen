import json
import logging
import os
from tqdm import tqdm
from transformers import AutoTokenizer
from vllm import LLM, SamplingParams

from utils import LogUtils

logger = LogUtils.get_logger(__name__, logging.INFO)

MODEL_DIR = '/path/to/local/model'

class VLLM:
    def __init__(self, model_name, temperature, repeat, parallel_size, batch_size):
        self.model_name = model_name
        self.temperature = temperature
        self.repeat = repeat
        self.parallel_size = parallel_size
        self.batch_size = batch_size
        self.model, self.tokenizer = self.load_model()

    def load_model(self):
        model_path = str(os.path.join(MODEL_DIR, self.model_name))
        llm = LLM(
            model=model_path,
            trust_remote_code=True,
            tensor_parallel_size=self.parallel_size,
            max_num_seqs=self.batch_size,
            max_num_batched_tokens=1024*self.batch_size,
            max_model_len=8192,
            gpu_memory_utilization=0.8,
            enforce_eager=True
        )
        tokenizer = AutoTokenizer.from_pretrained(model_path, trust_remote_code=True)
        return llm, tokenizer

    def get_sampling_params(self):
        if 'deepseek' in self.model_name:
            return SamplingParams(
                n=self.repeat,
                temperature=self.temperature,
                top_p=1,
                top_k=-1,
                logprobs=3,
                max_tokens=2048,
                stop_token_ids=[self.tokenizer.eos_token_id]
            )
        elif 'Qwen' in self.model_name or 'llama' in self.model_name:
            return SamplingParams(
                n=self.repeat,
                temperature=self.temperature,
                top_p=1,
                top_k=-1,
                logprobs=3,
                max_tokens=2048
            )
        else:
            raise NotImplementedError

    def batch_inference(self, prompts, file_handler):
        for i in tqdm(range(0, len(prompts), self.batch_size)):
            batch = prompts[i:i + self.batch_size]
            message_list = [
                [{"role": "user", "content": prompt['prompt']['instruction_prompt']}] for prompt in batch
            ]
            # for chat completion
            if 'deepseek' in self.model_name:
                prompt_token_ids = [
                    self.tokenizer.apply_chat_template(
                        messages, add_generation_prompt=True
                    ) for messages in message_list
                ]
                outputs = self.model.generate(
                    prompt_token_ids=prompt_token_ids,
                    sampling_params=self.get_sampling_params()
                )
            elif 'Qwen' in self.model_name or 'llama' in self.model_name:
                inputs = [
                    self.tokenizer.apply_chat_template(
                        messages, tokenize=False, add_generation_prompt=True
                    ) for messages in message_list
                ]
                outputs = self.model.generate(
                    inputs,
                    sampling_params=self.get_sampling_params()
                )
            else:
                raise NotImplementedError
            # deal with output
            for j, output in enumerate(outputs):  # batch size
                results = []
                probs = []
                for o in output.outputs:  # repeat
                    text = o.text
                    logger.debug(text)
                    all_probs = []
                    for idx, step_probs in enumerate(o.logprobs):  # output_len
                        # each probs is a Dict[int, Logprob]
                        chosen_token_id = o.token_ids[idx]
                        step = {
                            'chosen_token': {
                                'token_id': chosen_token_id,
                                'token': step_probs[chosen_token_id].decoded_token,
                                'rank': step_probs[chosen_token_id].rank,
                                'logprob': step_probs[chosen_token_id].logprob,
                            },
                            'top_tokens': []
                        }
                        for token_id, log_prob in step_probs.items():
                            step['top_tokens'].append({
                                'token_id': token_id,
                                'token': log_prob.decoded_token,
                                'rank': log_prob.rank,
                                'logprob': log_prob.logprob
                            })
                        all_probs.append(step)
                    logger.debug(all_probs[0])
                    results.append(text)
                    probs.append(all_probs)
                file_handler.write(
                    json.dumps({
                        'namespace': prompts[i+j]['namespace'],
                        'results': results,
                        'top_probs': probs
                    }) + '\n'
                )
