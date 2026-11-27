# -*- coding: utf-8 -*-
"""新版题库验收入口；Markdown 标记是内容结构，不再视作残留错误。"""
import sys
from test_bank import verify,verify_snapshot

if __name__ == '__main__':
    if sys.argv[1:]==['--reuse-bank']:
        verify_snapshot()
    elif not sys.argv[1:]:
        verify()
    else:
        raise SystemExit('用法：python verify_bank.py [--reuse-bank]')
