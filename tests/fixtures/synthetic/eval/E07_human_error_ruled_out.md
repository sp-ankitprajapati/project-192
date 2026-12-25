<!-- SYNTHETIC eval report, invented. expected: none -->
# DEV-1107: Wrong mixing speed, Batch T-307

## Description
The blender ran at 20 rpm instead of 15 rpm for Batch T-307.

## Investigation
Equipment logs, the blender controller and the materials were examined and ruled out as causes. The batch record step listed the speed in a table that also listed the next product's speed, and the operator read the wrong row.

## Impact assessment
Other batches made from the same batch record version were reviewed; the same step was performed correctly in all of them.

## Root cause
Operator error, made likely by an ambiguous batch record layout.

## CAPA
The batch record was redesigned to show one speed per step and the blender recipe now sets the speed automatically.

## Effectiveness check
The next 20 batches will be reviewed to verify the effectiveness of the redesigned record.

## Conclusion
The cause was operator error driven by the record layout. Blend uniformity met specification and the batch was released.
