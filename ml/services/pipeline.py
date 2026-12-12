from services.correction import run_correction
from services.segmentation import run_segmentation
from services.summarization import run_summarization
from services.transcription import run_transcription
from services.translation import run_translation

# The task specifies the action to run, the data to process and any additional options
class Task:
    # Data might be an image, text or any other type of data that the task will process
    # options is a dictionary that can contain any additional parameters such as
    # language
    def __init__(self, input: str, data: dict, options: dict = None) -> None:
        self.input = input
        self.options = options

        # Add here your action
        self.actions = {
            "Detect Lines": run_segmentation,
            "Transcribe": run_transcription,
            "Correct": run_correction,
            "Translate": run_translation,
            "Summarize": run_summarization
        }
        self.data = data


# runs the pipeline for a given task, including its dependencies
class Pipeline:
    def __init__(self, task: Task) -> None:
        self.task = task

        self.actions = {
            "Detect Lines": run_segmentation,
            "Transcribe": run_transcription,
            "Correct": run_correction,
            "Translate": run_translation,
            "Summarize": run_summarization
        }

    # run the action specified in the task, along with its dependencies
    def run(self):
        # if input in task matches exactly one of the actions, run that action
        result = {}
        if self.task.input not in self.actions:
            raise ValueError(f"Unknown action: {self.task.input}")

        # the only dependent steps are Detect Lines and Transcribe
        # Those two steps are always runed together
        if self.task.input == "Transcribe":
            # run Detect Lines first
            result["Detect Lines"] = self.actions["Detect Lines"](self.task.data, self.task.options)

        # the final action to run is the one specified in the task
        action_func = self.actions[self.task.input]

        print(f"Running action: {self.task.input}")
        # save the result of the action in the result dictionary,
        # using the action name as the key
        result[self.task.input] = action_func(self.task.data, self.task.options)

        return result
