# Motion graphic

Each scene draws its data from `graphic`. Without it, the scene shows title, text and callouts only. Parts appear one after another and are complete at about 60% of the scene.

```json
{ "type": "line_chart",
  "x": { "label": "Time", "unit": "h" }, "y": { "label": "Plasma concentration", "unit": "mg/L" },
  "series": [ { "name": "Oral", "points": [[0, 0], [1, 6], [2, 8.2], [4, 5.6]] } ],
  "markers": [ { "x": 2, "y": 8.2, "label": "Peak" } ] }
```

| `type` | Fields |
| :--- | :--- |
| `line_chart` | `x`, `y` (`label`, `unit`, optional `min`, `max`), `series`, optional `markers` |
| `loop_chart` | the same; points in order of time, closed for you, arrows show direction (pressure-volume, flow-volume) |
| `bar_chart` | `y`, `bars` (`label`, `value`, optional `error`), `error_label` (`SD`, `SE`, `95% CI`) |
| `pathway` | `steps` 2 to 8: `text`, optional `detail`, `effect` (`increase`, `decrease`), `link` (word on the arrow) |
| `algorithm` | `nodes` 2 to 12: `id`, `text`, `kind` (`start`, `decision`, `action`, `alert`); `edges`: `from`, `to`, `label`. A decision needs at least two labelled edges |
| `table` | `columns` 2 to 5, `rows` 1 to 8 |

- Use real numbers with a source in `citation_tag`. For a typical curve without data put "Schematic" in the title.
- Give enough points for a smooth curve: lines join the points exactly, nothing is smoothed.
- Leave `min` and `max` out unless they matter: a value outside them is refused, and the axis of a `bar_chart` always includes 0.
- An edge label has at most 40 characters; it is broken into lines.
- Series differ by colour and by dash, never by red and green alone.
- Text shrinks a little to fit. If it still does not fit, the render stops and says which text: shorten it or split the scene.
