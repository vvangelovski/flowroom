# Exchange a workflow with Studio

Start `python -m flowroom studio` on loopback. Choose Maintenance, select the panel on the graph, change a route, then use Undo and Redo to compare. Restore the original, export BPMN and import it again. Save the JSON scenario separately to retain the simulated commands. Inspect the definition before adopting any imported logic.

```python
from flowroom.bpmn import load_bpmn, export_bpmn
from flowroom.samples import example

for domain in ("maintenance", "procurement"):
    model = example(domain)
    xml = export_bpmn(model)
    assert load_bpmn(xml).document == model.document
    assert load_bpmn(xml, version=8).version == 8
```

## File conversion

```sh
python -m flowroom init procurement > purchase.json
python -m flowroom export-bpmn purchase.json > purchase.bpmn
python -m flowroom import-bpmn purchase.bpmn > restored.json
python -m flowroom check restored.json
```

## Supported profile

| XML | Meaning |
|---|---|
| Main process with local calls, one start, sequence flows and ends | Local control flow |
| userTask | Human stage with seats and threshold |
| exclusiveGateway | Boolean field name and default edge |
| receiveTask and serviceTask | Wait and effect handler reference |
| intermediateCatchEvent and interrupting boundaryEvent | Whole seconds such as PT60S. Boundary timers attach to tasks or waits |
| eventBasedGateway | Isolated message alternatives with an optional timeout |
| Noninterrupting boundary timer | One isolated reminder task at the root |
| Error and escalation boundaries | Catch-all service failures with a valid lease |
| multiInstanceLoopCharacteristics | Fixed human tasks and bounded completion counts |

The exporter marks the process non-executable. Keep the urn:flowroom:1 attributes for identifiers, version and execution settings. Another editor may discard them. Verify the JSON diff and replay representative cases after any external edit. Use native JSON for arbitrary early quorums. Uniform parallel approval instances can export a literal completion threshold. See the Studio and BPMN chapter for structured regions and diagram bounds. Geometry helpers preserve edge waypoints separately. This profile excludes scripts, general expressions, pools and collaboration. The Studio request body, including JSON encoding, is capped at 64 KiB. CLI XML input is limited to 512 KiB and rejects declarations beginning with `<!` including comments. Import is a model conversion, never a permission check.
