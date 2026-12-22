"""Scheduled maintenance jobs: the ``fsa-jobs`` CLI (spec 5.1).

- ``runner``: ``Job``, ``JobContext``, ``run_job`` and ``for_each_item``, the run rules every
  command follows (one run at a time, counts, exit codes, the summary line, the ``job_run``
  audit event).
- ``cli``: the typer app, one subcommand per job, each a thin call into its module.
- One module per job (or per family of jobs): ``reset_stuck``, ``purges``, ``purge_pdfs``,
  ``sweep_orphans``, ``deletions``, ``reparse``, ``rewrap_keys``, and ``owner`` (the owner
  tools: ``resolve-feedback``, ``clear-merchant-name``, ``inactivity-report``).

Jobs run with their own database login (a member of ``fsa_jobs``) and import ``app.config``,
``app.identity``, ``app.db``, ``app.storage``, ``app.crypto`` and ``app.parsers``; never
``app.api``.
"""
