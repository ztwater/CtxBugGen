import logging
from openai import OpenAI

from utils import LogUtils

logger = LogUtils.get_logger(__name__, logging.INFO)

class LLM:
    def __init__(self, model, url, api_key, temperature):
        self.model = model
        self.url = url
        self.api_key = api_key
        self.temperature = temperature

    def send_request(self, message_history):
        client = OpenAI(
            base_url=self.url,
            api_key=self.api_key
        )
        logger.debug(f"Create client with url: {self.url}")
        retry_count = 0
        logger.debug(f"messages: {message_history}")
        while retry_count < 3:
            try:
                response = client.chat.completions.create(
                    model=self.model,
                    messages=message_history,
                    temperature=self.temperature,
                    top_p=1,
                    logprobs=True,
                    top_logprobs=3,
                    # extra_body = {"enable_thinking": False} # for qwen series
                )
                break
            except Exception as e:
                logger.warn(e)
                retry_count += 1
            logger.warn(f"Retry count: {retry_count}")
        else:
            raise Exception("Unknown exception exists, please check the output.")
        logger.info(f"Input tokens: {response.usage.prompt_tokens}, "
                    f"Output tokens: {response.usage.completion_tokens}.")
        # logger.info(response.choices[0])
        top_log_probs = []
        try:
            if self.model.startswith('qwen'):
                log_prob_content = response.choices[0].message.logprobs['content']
                for c in log_prob_content:
                    tmp_top_log_probs = dict()
                    tmp_top_log_probs['chosen_token'] = {
                        'token': c['token'],
                        'logprob': c['logprob']
                    }
                    # collect top tokens
                    top_tokens = []
                    for token in c['top_logprobs']:
                        item = {
                            'token': token['token'],
                            'logprob': token['logprob']
                        }
                        top_tokens.append(item)
                    tmp_top_log_probs['top_tokens'] = top_tokens
                    top_log_probs.append(tmp_top_log_probs)
            else:
                log_prob_content = response.choices[0].logprobs.content
                for c in log_prob_content:
                    tmp_top_log_probs = dict()
                    tmp_top_log_probs['chosen_token'] = {
                        'token': c.token,
                        'logprob': c.logprob
                    }
                    # collect top tokens
                    top_tokens = []
                    for token in c.top_logprobs:
                        item = {
                            'token': token.token,
                            'logprob': token.logprob
                        }
                        top_tokens.append(item)
                    tmp_top_log_probs['top_tokens'] = top_tokens
                    top_log_probs.append(tmp_top_log_probs)
        except AttributeError as e:
            logger.error("No output token log probabilities found.")
        return response.choices[0].message.content, top_log_probs
