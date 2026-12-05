"""Keep tests away from the real local stores (credits ledger, MCP tokens)."""
import os, tempfile
_d = tempfile.mkdtemp(prefix='mv-test-')
os.environ.setdefault('MV_CREDITS', os.path.join(_d, 'credits.json'))
os.environ.setdefault('MV_MCP_TOKENS', os.path.join(_d, 'mcp_tokens'))
