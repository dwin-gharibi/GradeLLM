# Grade your first Python solution

Grade a function that adds two integers, then change one line to see a failing test.
Use an instructor account in a practice workspace. The [Docker preview](preview.md)
saves assignments, submissions and grades in the project database. This exercise
requires sandbox tests and a running grading worker.

## 1. Set the question and rubric

Open **Grade work** and choose **Create a question** under **Question source**.

| Field | Enter or select |
| --- | --- |
| Question title | Sum two integers |
| Question and instructions | In `solution.py`, write `add(a, b)` to return the sum of two integers. Handle positive numbers, negative numbers and zero. Return the answer without printing it. |
| Scoring rubric | Create a single-criterion rubric |
| What earns full credit? | Award 10 points for correct sums across all signs and zero without printing, 5 for a function that handles positive pairs but misses other requirements, and 0 if it cannot add positive pairs. |
| Maximum points | 10 |
| Include test results in the score | Enable this option and leave **Test weight** at 40%. |

Choose **Save and continue**. This saves a reusable question with one criterion,
**Correctness**.

## 2. Submit a solution

Enter `Example learner` for **Learner name**. Paste this into **Solution text**.

```python
def add(a, b):
    return a + b
```

The **Solution file name** field appears once you paste the answer. Change
`solution.txt` to `solution.py` to enable Python highlighting and make the
function importable by the test. Select **Choose judges and tests**.

## 3. Check negative numbers

In **Judge panel**, select a [configured judge](preview.md#choose-a-judge).
For model feedback, choose an available online provider and check the
responding model in **Judge arena** after grading. The local heuristic
can report measured signals without interpreting the instructions.

For a written answer without executable tests, leave **Include test results in
the score** off when you create the rubric.

1. Select **Add test suite**. Set **Name** to `Integer sums` and **Identifier** to
   `integer-sums-demo`. Keep the shell runtime and select **Correctness** under
   **Scores which criterion**.
2. Select **Add a case**. Set **Key** to `negative` and **What it checks** to
   `Adds two negative integers`. Keep **Expected exit code** at `0` and **Points** at `1`.
3. Paste the following into **Command** for the sandbox to run.

   ```sh
   python -c 'from solution import add; assert add(-1, -2) == -3'
   ```

4. Select **Define**. Check that **Integer sums** is selected and says
   **Correctness · Counts toward execution**. Select **Start grading**.

## 4. Review the result

When the run finishes, open **Tests**. Under **Instructor tests**, expect
**1 passed · 0 failed**. In **Breakdown**, find **Correctness** to inspect the
score. With both sources available, the judge contributes 60% and execution
contributes 40%. A passing test alone cannot guarantee 10 points.

Check the code against the remaining requirements, including `add(0, 3)` and
`add(4, -7)`. If the score needs correction and you have permission, select
**Override**, enter **New score** and a **Reason**, then **Save**. GradeLLM keeps
the original score and uses corrections for judge calibration. If you see
**Held for human review**, read the reason. You can leave the practice grade on hold.

If you edit a released score, the learner loses access to the grade and report
until you release the revision. Check the recalculated total, any late deduction
and the revised feedback before releasing again.

The [review example](http://localhost:3000/#grade-review) shows how a sign error in this exercise can lead two judges to different conclusions.

![An instructor checks a negative-number test before adjusting the score and releasing feedback.](assets/screenshots/instructor-review.jpg)

## 5. See the difference

Return to **Grade work**, select **Sum two integers** under **Question source**
and choose **Continue to solution**. Use another sample learner and replace
`return a + b` with `return abs(a + b)`. Keep the same filename, judge and suite.
Grade again. This time **Tests** should show **0 passed · 1 failed** because the
function returns `3` instead of `-3`. In **Compare**, select both runs and open
**Correctness** to see which evidence changed.

[See how GradeLLM runs tests, combines scores and handles review](system-design.md).
