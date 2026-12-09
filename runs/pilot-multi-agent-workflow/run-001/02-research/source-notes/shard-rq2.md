# Source notes (shard-rq2)

- [C2] Execution can pause for approval input, persist state via a checkpointer keyed by thread ID, and resume with Command(resume=...). (https://docs.langchain.com/oss/python/langgraph/interrupts, locator: approval_node interrupt() example; Resuming interrupts)
- [C3] Durable execution resumes from the last recorded state without reprocessing completed steps. (https://docs.langchain.com/oss/python/langgraph/durable-execution, locator: definition paragraph)
