# From source checkout to reader review

## Set the print profile

For a new profile start with a 10 mm left and right margin. Use 8–30 mm when a venue, binding or long expression requires it. The profile accepts black and white or a red accent. Pair every color cue with text or shape. Keep the author and affiliation separate. A descriptive section title names the argument and its subtitle explains the decision the reader can make.

The following commands assume the four command-line programs are installed and the sibling checkouts are present. They read trusted local files only. The example extracts the margin from the validated profile.

```sh
aii-config check examples/energies.json > review.json
side=$(python -c 'import json;print(json.load(open("examples/energies.json"))["layout"]["side_mm"])')
aii-publish --side-mm "$side" --index finite-index.json -o finite.pdf ../aii-publish/examples/finite.md
aii-publish --side-mm "$side" -o finite.html ../aii-publish/examples/finite.md
aii-visualize render ../aii-visualize/examples/erasure.json ../gnn-viz/docs/manuscript/erasure.csv --out erasure
aii-visualize verify ../aii-visualize/examples/erasure.json ../gnn-viz/docs/manuscript/erasure.csv --out erasure
aii-software scan ../gnn-viz ../aii-publish ../aii-visualize > dependencies.json
```

The [figure renderer](https://github.com/ActiveInferenceInstitute/aii-visualize) uses a dedicated specification for axes, text, color and the input digest. Check its source digest against the corresponding profile field. Inspect the SVG at print size and compare every series with the accessible table.

## Insert one statement before the first display

Work on a copy. Regenerate the index, PDF and HTML. Check that local references move with the target, that an external citation retains its published number and that authored chapter titles remain legible in the contents. Inspect deep headings, long displays, figure captions, cross-references and footers in the final paper. A successful source preview alone cannot establish page geometry.

## Qualify the next version

Keep the locked environment available. Give [aii-software](https://github.com/ActiveInferenceInstitute/aii-software) a reviewed release catalog and compare candidate outputs in isolation. Record the input hashes, environment, tests and expected differences. Check mathematical identities, plotted values, proof statements and page layouts independently. A matching dependency range is only the first check. Keep old releases and evidence immutable.
