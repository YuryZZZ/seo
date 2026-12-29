# Imports

`complete_waterfall_field_library.json` is the generated source file for the expanded local-service library (192 fields).

Regenerate it with:

```powershell
python scripts/generate_local_service_library.py
```

Then run:

```powershell
pnpm db:init
pnpm db:seed
pnpm db:import-full-field-library
pnpm db:validate-field-library
```
