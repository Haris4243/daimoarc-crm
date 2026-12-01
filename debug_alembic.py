#!/usr/bin/env python
"""Debug script to check alembic upgrade behavior."""

import alembic.command
import inspect

# Get the upgrade function
upgrade_func = getattr(alembic.command, 'upgrade')
print(inspect.getsource(upgrade_func))

# Now check ScriptDirectory.run_env
from alembic.script.base import ScriptDirectory
print("\n\n=== run_env source ===")
run_env_func = getattr(ScriptDirectory, 'run_env')
print(inspect.getsource(run_env_func))

# Now check if there's a way to pass config to env.py context
# The key is: how does env.py get the config?
# In alembic 1.14.x, after env.py is executed, the EnvironmentContext
# sets up context.configure() which then provides the config

# Let's check how context is set up
from alembic import environment
print("\n\n=== EnvironmentContext source ===")
print(inspect.getsource(environment.EnvironmentContext))

# Check the get_context method and config attribute
print("\n\n=== Checking how config is accessed ===")
from alembic.environment import EnvironmentContext
ec = EnvironmentContext.__dict__
print("EnvironmentContext dict keys:", [k for k in ec.keys() if not k.startswith('_')])

# Now let's understand the actual fix needed
# The problem is that in env.py, we do:
#   from alembic import context
#   config = context.config
# But context.config doesn't exist at module level
#
# The fix should be to NOT use context.config directly
# Instead, we should use get_context().config or similar

print("\n\n=== Checking get_context ===")
ctx_module = __import__('alembic.context', fromlist=['context'])
print('get_context callable:', callable(ctx_module.get_context))
print('get_context signature:', inspect.signature(ctx_module.get_context))