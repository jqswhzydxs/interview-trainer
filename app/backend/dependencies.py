from fastapi import Request


def engine(request: Request):
    return request.app.state.engine
