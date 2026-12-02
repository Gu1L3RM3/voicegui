"""Worker error. The codes are the values of `voicegui.domain.errors.ErrorCode`."""


class WorkerError(Exception):
    def __init__(self, code: str, detail: str = "", fatal: bool = False):
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail
        self.fatal = fatal  # the process is no longer trustworthy and must exit after answering
