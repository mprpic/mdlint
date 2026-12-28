+++
# decoy = "in a comment"
title = """
decoy = 1
[decoy]
"""
"quoted key" = 1
  indented = [
  "decoy = 1", # ]
  "[decoy]",
]
dotted.decoy = 1
dotted.other = '''
decoy = 2'''

[table]
decoy = 1
title = "Not the title of the document"

[parent.decoy]
a = 1

[[array]]
decoy = 1

[[array]]
decoy = 2
+++

# TOML keys
