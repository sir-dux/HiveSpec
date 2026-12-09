# QA Gate Checklist

Run ID:

## Gate G5

- [ ] Every blocking acceptance criterion has been executed or checked.
- [ ] Each acceptance criterion is traced to evidence or test output.
- [ ] No blocking defect remains.
- [ ] All tests in the affected change set and regression set have results.
- [ ] Failed results are listed with severity and a specific DEV handoff.
- [ ] The QA report status is `PASS` or `FAIL`.
- [ ] The report contains no waiver that bypasses a failed gate.
- [ ] The delivery packet contains only QA-reviewed artifacts.

Decision:

- [ ] PASS
- [ ] FAIL

On FAIL:

- Route to `DEV` with the defect list.
- Increase the attempt count.
- Stop and route to `USER` if `max_attempts` is reached.
