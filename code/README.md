# Source Code

This folder contains all source code for *CtxBugGen* and our evaluation, its directory overview is as follows:

```
code/
├─ base_benchmark/
│  ├─ ClassEval_data.json
├─ config/
├─ perturbed/
├─ prompts/
│  ├─ templates/
│  │  ├─ PROMPT_TEMPLATE.txt
│  ├─ PROMPT.jsonl  # concrete prompts
├─ src/
│  ├─ CtxBug/
│  ├─ edits/
│  ├─ ... (python scripts)
├─ output/
├─ test/
├─ requirements.txt
├─ README.md
```

`base_benchmark`/ includes the necessary data of base benchmark, e.g., ClassEval. Please refer to its [original repository](https://github.com/FudanSELab/ClassEval/) for further assistance. (Thanks for the support!!!)

`config/` includes the text file for api keys, please input the keys (if you have multiple) in separate lines without any blank spaces.

`perturbed/` is an intermediate directory which stores the parsed ASTs, code differencing results, perturbed code templates, perturbed locations etc. (See Step 2, 4, and 5 for details.)

`prompts/` includes the concrete prompts we used and its templates in the subfolder `templates/`. For your convenience, you can check the templates for a quick look.

`src/` includes all the source code, including the scripts for prompt building, test execution, LLM inference and evaluation. It also contains two subfolders:`src/CtxBugGen/` includes the *CtxBugGen*'s benchmark construction scripts (perturbation, syntactic matching, obfuscations, etc.). `src/edits/` includes utility code for GumTree parsing.

`output/` is the target directory for LLM-generated outputs. We include all the LLMs' outputs in the `output/CtxBugs/`, `output/NoCtxBugs/`, and `output/IsoBugs`/directories. To free the space (~500MB), we delete the `'top_probs'`field with generated token probability.

`test/` is the target directory for test execution outputs. We include all the test outputs in the `test/CtxBugs/`, `test/NoCtxBugs/`, and `test/IsoBugs`/directories.

The specific step to replicate all of our experiment is in the following:

## 1. Environment Setup

```shell
# create a conda environment consistent with the base benchmark, i.e., ClassEval
$ conda create -n CtxBugEnv python=3.10
$ conda activate CtxBugEnv

# install all required dependencies
$ pip install -r requirements.txt

# add gumtree to system path 
# export PATH=/path/to/root/CtxBugGen/code/src/gumtree-4.0.0-beta4/bin:$PATH
```

## 2. Task-Specific Perturbation (Section 3.2)

This step parses code into ASTs and uses syntactic rules to perturb the code, it also employ a method-level code obfuscation (in Section 3.3) simultaneously.

```shell
$ cd src/
$ python perturb.py 
```

After this step, you will get an `initial` folder in the `perturbed` directory, with 410 subfolders (each for a method in ClassEval) including the parsed AST `ast.txt`, perturbed code template `perturbed_code.json`, perturbed locations `perturbed_data.json`, mappings for obfuscation and deobfuscation. The solution code from the benchmark`solution_code.py`is also included.

## 3. LLM-Based Variant Generation (Section 3.3)

This step first creates infilling prompts by running:

``` shell
# build prompts for variant generation, this step is model-agnostic and the --data model argument is optional
$ python build_prompts.py --template_name cloze --output_file cloze --data_model model
$ python build_prompts.py --template_name cloze-lib --output_file cloze-lib --data_model model

cat ../prompts/cloze-lib.jsonl >> ../prompts/cloze.jsonl
```

Then run LLM to inference and their outputs will be found in the `output` folder.

```shell
# run prompts with the created prompt (cloze), the generator model (MODEL-G)
# if you need the token probs, then add an argument "--get_prob"
$ python run.py --prompt_name cloze --model MODEL-G
```

## 4. *CtxBug* Identification (Section 3.4)

This step executes the tests for each variant and uses syntactic differencing to check the presence of *CtxBugs*. After this, the statistics during this process will be illustrated and a new version of benchmark are created. The intermediate data will be created at the `perturbed/MODEL-G/`.

```shell
# only needs the generator model
$ python identify_conflict.py --prompt_name cloze --model MODEL-G
```

## 5. Experimental Setup for Evaluation (Section 4)

This step first employ a class-level obfuscation by specifying the generator model and the setting. For *code w/ CtxBugs*, please use 'adapt' as the value for the `'–mode'` argument.

```shell
$ python class_level_obfuscation.py --data_model MODEL-G --mode adapt
```

For *code w/o CtxBugs*,  please use 'infill' as the value for the `'–-mode'` argument.

```shell
$ python class_level_obfuscation.py --data_model MODEL-G --mode infill
```

While for *code w/ IsoBugs*, please follow the instruction here (which is similar to Step 3 and Step 4 above):

```shell
# build inject-bug prompts
$ python build_prompts.py --template_name inject-bug --output_file inject-bug-MODEL-G --data_model MODEL-G

# conduct bug identification
$ python identify_conflict_for_bug_injection.py --prompt_name inject-bug --model MODEL-G

# finally class-level obfuscation
$ python class_level_obfuscation.py --data_model MODEL-G --mode debug
```

This step will create necessary files at the `perturbed/MODEL-G/`. for prompt construction in the next step.

## 6. LLM Inference For Adaptation

This step creates prompts for adaptation in *code w/ CtxBugs*, *code w/o CtxBugs*, and *code w/ IsoBugs* settings. The prompts will be created at the `prompts` folder. Then use API or local models to inference. Outputs will be found in `output`folder.

```shell
# build prompts for code w/ CtxBugs, code w/o CtxBugs and code w/ IsoBugs, please input the generator model (MODEL-G) and specify a prompt name.
$ python build_prompts.py --template_name adapt --output_file adapt-MODEL-G --data_model MODEL-G
$ python build_prompts.py --template_name infill --output_file infill-MODEL-G --data_model MODEL-G
$ python build_prompts.py --template_name debug --output_file debug-MODEL-G --data_model MODEL-G

# run prompts with the created prompt (PROMPT_NAME), the tested model (MODEL-T)
# if you need the token probs, then add an argument "--get_prob"
$ python run.py --prompt_name PROMPT_NAME --model MODEL-T
```

## 7. Evaluation

After LLM's adaptation, you can run the `evaluate.py` to obtain the final results. It will automatically execute tests and syntactic checking for *code w/ CtxBugs*, *code w/o CtxBugs*, and *code w/ IsoBugs* settings. Their pass@1, RR and performance differences are calculated and reported.

```shell
# input the model str of the generator model and the tested model 
$ python evaluate.py --data_model MODEL-G --test_model MODEL-T
```

