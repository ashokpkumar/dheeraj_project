# Updated Release-Pend Macro Changes

## Revision

- Macro revision updated to `2026.11.13`.
- The updated macros are located in this folder:
  `Updated_NewPendRelease_Macro`.

## Key Behavioral Changes

### Payee safeguard

Before release-pend processing starts, the macro checks the `S1CELL_PAYEE` setting.

- If `PAYEE` is set to `1`, the macro displays a warning.
- The user must confirm that processing should continue.
- Processing stops if the user declines the warning.

### New rule fields

The macro now supports and imports these additional rule settings:

| Setting | Main worksheet column | Rule sheet column | Purpose |
|---|---:|---:|---|
| BN Code | `AJ` | `AX` | Applies the BN code |
| BN Quantity | `AK` | `AZ` | Applies the BN quantity |
| OI Indicator | - | `BD` | Sets the Other Insurance indicator |
| Provider Internal Number | - | `CK` | Updates the provider internal number |
| Provider ZIP | - | `CL` | Updates the provider ZIP |
| New Place of Service | `S` | `CM` | Updates the place of service |
| New Type of Service | `U` | `CN` | Updates the type of service |

The rule settings loader reads these fields and applies them to the main worksheet when populated.

### HCFA and UB processing updates

- HCFA processing supports applying BN Code and BN Quantity values.
- HCFA processing supports updating New Place of Service and New Type of Service values.
- UB processing supports applying BN Code and BN Quantity values.
- UB processing supports updating the OI Indicator, POS, and TOS values.
- The BN quantity setting is applied to the relevant claim service section.

### Reflection session support

The updated shared terminal module adds support for `REFLECTION` sessions in addition to `ATTACHMATE` and `IBM PCOMM`.

New/updated reflection handling includes:

- Listing available Reflection sessions.
- Selecting a Reflection session.
- Reading the active screen.
- Sending terminal keys.
- Reading cursor row and column positions.
- Waiting for the terminal cursor and input-ready state.

### CPI indicator handling

CPI indicator removal and logout handling are retained and reorganized in the updated Wauben module.

- `DELCPI` controls whether CPI indicator removal is applied.
- `DCPIND` supplies the CPI indicator value to remove.
- When CPI removal is unsuccessful or returns to `CPS700.01`, the macro records the terminal state and backs out as needed.

## Macro Structure Changes

The updated folder uses fewer and clearer module names:

| Updated module | Previous or related module |
|---|---|
| `AAIUtilization.txt` | `Modules_MGCUtilizationLog.txt` |
| `MicrosoftExcelObjects_MN (Main).txt` | `MicrosoftExcelObjects_Sheet1 (Main).txt` |
| `oHCFA.txt` | `Modules_oHCFA.txt` |
| `oUB.txt` | `Modules_0UB.txt` |
| `oMapping.txt` | `Modules_Columns_Mapping.txt` |
| `oShared.txt` | Terminal/session and shared helper logic |
| `oWauben.txt` | Rule loading and business-processing logic |

The implementation responsibilities were reorganized significantly. Several old and new procedure names differ even when their behaviors are related.

## Python Accommodation Checklist

Python code should be updated to account for these macro changes:

1. Add support for the seven new rule fields.
2. Extend rule validation and mapping for the new columns.
3. Include the `PAYEE IS SET TO 1` confirmation behavior or its equivalent guard.
4. Support Reflection as a session type if terminal automation is included.
5. Preserve BN Code and BN Quantity handling for HCFA and UB claims.
6. Preserve CPI indicator removal behavior.
7. Account for the new macro revision value: `2026.11.13`.

No Python implementation changes were made for this summary.
