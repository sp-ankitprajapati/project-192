<!-- SYNTHETIC test fixture: an invented, reasonably thorough deviation report. -->
# Deviation DEV-0003: Mixer stopped early, Batch Z-303

## Description
The granulation mixer stopped after 8 minutes instead of the 12 minutes set in the batch
record for Batch Z-303.

## Investigation
Equipment logs and the mixer's electronic audit trail were reviewed. The timer relay failed
intermittently in a bench test and the failure was reproduced twice. Operator actions, raw
materials and the batch record instructions were reviewed and ruled out as causes.

## Root cause
A worn timer relay in mixer M-04 stopped the mixing step early.

## Impact assessment
All other batches mixed on M-04 since its last calibration (Z-290 to Z-302), and batches of
other products made on M-04 in that period, were reviewed. Their audit-trail mixing times
matched the batch records.

## CAPA
- The relay was replaced and the mixer requalified.
- Preventive maintenance was updated to replace the relay every 12 months.
- An alarm was added that stops the batch if mixing ends early.

## Effectiveness check
Audit-trail mixing times for the next 30 batches on M-04 will be compared with the batch
records; the actions are effective if all match.

## Conclusion
The root cause was equipment failure. Batch Z-303 was rejected. The actions address the cause
on M-04 and in the preventive maintenance program.
