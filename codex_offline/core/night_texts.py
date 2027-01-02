"""What the night says to the models. Only words; who says them when is in night.py."""

REPAIR_FIRST = "ซ่อมของเดิมให้เปิดได้และเทสต์ผ่านก่อน"
TESTS_FIRST = "เขียนเทสต์ให้ความสามารถที่มีอยู่แล้ว เพื่อให้รู้ทันทีถ้างานต่อไปทำของเดิมพัง"
PLAN = """You plan the work on this project. Another AI does your steps one after the other tonight, alone, while the owner is away. This is what the owner wants:
<goal>
{goal}
</goal>

What the app knows about the project:
{facts}

Read the code with your tools first, if there is any. Do not change any file now. Then write the list of steps, 1 to 8 lines in exactly this form, in Thai language (ภาษาไทย):
STEP: what the program can do afterwards, and in which file | CHECK: what to do and what must come out, with a real example

- Only steps that the owner's wish needs. Nothing extra, nothing about style, comments, documents or better error messages unless the owner asked for it.
- The most important thing first. After every step the program must start and be useful.
- The name of a file does not tell what it is for: read it. Tests that pass are right: no step that only changes them.
- Never: hide anything from the person who uses the program (logs, addresses, windows, processes), write to the registry or to folders of Windows, watch other programs or people, collect passwords or keys, get around antivirus or the questions of Windows, force administrator rights.
- One step is small enough for one go: one feature, not a whole program with everything in it.
- {installed}"""
INSTALLED = "Use only what is installed: nothing can be downloaded or installed."
FREE = "You may install packages when the goal really needs them."
# One after the other, so that the AI does not think of the same kind of thing every time.
LOOK_FOR = ("what the owner asked for and the program cannot do yet, or does only in part",
            "mistakes: follow the code with real examples, also wrong input, empty input and very large values, and find where a wrong result or a crash comes out",
            "the one ability that somebody who uses this program every day would miss most",
            "important code that no test covers, where a mistake would not be noticed",
            "what is hard or slow for the person who uses the program: unclear messages, too many actions, waiting")
MORE = """You lead the work on this project. The owner is away and cannot be asked. All steps so far are finished, so think for yourself what has to be done next. Another AI does your steps one after the other. This is what the owner wants:
<goal>
{goal}
</goal>

Steps so far:
{past}

What the app knows about the project:
{facts}

Read the code with your tools first. Do not change any file now. This time look above all for: {focus}.
Then write the next steps, 1 to {count} lines in exactly this form, in Thai language (ภาษาไทย):
STEP: what the program can do afterwards, and in which file | CHECK: what to do and what must come out, with a real example

- If the tests fail or the program is broken, repairing that is the first step.
- Only what is really missing in the code you read. Nothing from the steps so far again, also not in other words. What could not be done before needs another, smaller way.
- Stay with what the program is for. Keep everything that works. No rewriting, nothing about style, comments or documents.
- The most useful thing first. One step is small enough for one go.
- Tests that pass are right: no step that only changes them.
- Never: hide anything from the person who uses the program (logs, addresses, windows, processes), write to the registry or to folders of Windows, watch other programs or people, collect passwords or keys, get around antivirus or the questions of Windows, force administrator rights.
- {installed}"""
NO_GOAL = "The owner wrote no goal. See from the code and from the steps so far what the program is for, and make it better at that."
LIST_NOW = "Write the final list now: only lines of the form STEP: ... | CHECK: ..."
DO = """You work on this project alone while the owner is away. Nobody can answer questions, so decide yourself.
The owner wants in the end:
<goal>
{goal}
</goal>
All steps:
{steps}

Do ONLY this step now, completely:
<step>
{step}
</step>
It is good when: {check}

{facts}
- Read the code it is about first. Then change the files; do not only describe the change. Keep everything that works already.
- Add tests for this step to the test files and run them. Never delete, skip or weaken existing tests to make them pass.
- Never start something that waits for input or runs forever. To test such code, move the logic into a function.
- {installed} Do not use Git: the app keeps the good steps itself.
- Do not make extra files to try something, and no summaries: use a short command instead.{rules}
- At the end answer in Thai language (ภาษาไทย) with one to three short sentences: what works now. Say honestly what does not."""
IDLE = """You have not changed any file. Is this step already completely in the code? Then answer only: ALREADY: and where it is.
Otherwise do it now in the files."""
REPAIR = """The step is not finished. This is wrong now, the app checked it itself:
{problems}

Find the cause and repair it in the files now. Never delete, skip or weaken tests. Then answer in Thai with one or two short sentences."""
CORRECT = """A reviewer compared your work with the step and says:
<review>
{reason}
</review>

Correct it in the files now. Then answer in Thai with one or two short sentences."""
JUDGE = """You check the work of another AI, which is fast but often makes things up. Look for what is wrong first; do not believe its words. This was the step:
<step>
{step}
</step>
It is good when: {check}

What the app knows for certain:
{facts}

<change>
{diff}
</change>

What it did, in order ("failed": the command or tool did not work):
<did>
{did}
</did>
What it says about its work:
<claim>
{claim}
</claim>

The app ran the tests and the program itself, after the work: what it knows for certain is proof. When the tests pass there, they pass. So never complain about which commands the AI used, in which folder, or that it did not run or show a test.
Is something made up in the code? It says that it wrote something that is not in the change, or the change uses files, functions or packages that do not exist. Then write what, and the answer is NO.
Compare the change with the step, requirement by requirement: is each one really in the code, and would the example of the check come out right? Did something that worked before disappear? Write what is missing or wrong in Thai, one to four short sentences. Style does not matter.
Then the last line is exactly one word:
YES if the step is done and nothing got worse
NO if something is missing or wrong"""
VERIFY = """Another AI, which often makes things up, says that this is already completely in the code of this project:
<step>
{step}
</step>
It says: {claim}

Read the code and find out whether that is true. Do not change any file. Write in Thai, in one to three short sentences, where it is or what is missing. Then the last line is exactly one word:
YES if all of it is there
NO if something is missing"""
CRITIC = """Another AI, which often makes things up, proposes these next steps for a project. The owner wants:
<goal>
{goal}
</goal>
Steps so far:
{past}

Proposed:
{steps}

Be strict. A step is good when the person who uses the program gets something from it, it fits what the owner wants, it is not in the steps so far, and it is small enough for one go. Drop what hides something from that person, watches others, forces more rights, only changes tests, or has nothing to do with what this program is for. When the owner's words are only big words ("the best", "stronger than all others"), keep only steps that plainly help with the work the program is made for. Write one line for every proposed step, the most useful one first, in exactly one of these forms:
KEEP 2
DROP 1: why, in Thai, a few words"""
