"""Ask AI: a person asks a failure helper plugin why a build, a check or an instance failed (docs/ADMIN_GUIDE.md).

    service.py    who may ask about what, the questions and their answers, running one in the background
    evidence.py   what the plugin is told about the failure, secrets hidden
    files.py      the branch's files it may read
    run.py        what it may use while it answers: files, its outbound address, and the limits
    usage.py      questions and tokens of the month, and the limits on asking

Off until an administrator turns it on (ASK_AI_ENABLED), a failure helper is installed and ready, and it is on for the
project. The answer is text: the panel does nothing because of it.
"""
