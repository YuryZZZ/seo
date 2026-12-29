import os; import sys; sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '../src')))
from automation.fields.section_k import K1_AIAuthenticityScore
assert K1_AIAuthenticityScore().automate({}).score > 80
print('Tests passed')
