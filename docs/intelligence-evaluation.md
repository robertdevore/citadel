# Intelligence evaluation

**Historical alpha evaluation.** Live Analyst is excluded from 0.1.0. The instructions below refer to the experimental implementation at `d37c1db`. Use that revision to reproduce its model tests.

The North Pier dataset contains eight fictional text documents and three questions. Each question identifies the expected lexical candidates and the records that answer it. Line annotations identify expected entity and claim candidates. The original and its relay have identical source bytes, so retrieval scores document IDs while corroboration groups original digests. [Fixture](../evals/fixtures/intelligence-quality.json), [acceptance spec](../specs/intelligence-evaluation.spec.yml)

## Deterministic checks

Run `python3 tests/intelligence_quality.py` from the checkout after building Citadel. The runner creates a disposable vault through the CLI. It checks extracted text and original digests, exact candidate spans, and provenance from typed claims to verified originals. It checks curated same-name entities and graph endpoints, chronological ordering, rejection of an ambiguous date, support and contradiction groups, hypothesis confidence, one recorded information gap, dossier evidence-gap detection and completeness, classification propagation, and scope denial. An unsupported claim must stay visible as insufficient evidence. The runner scores the frequency of unsupported findings against the one annotated finding expected in the generated report.

The annotated case is part of the [deterministic Kujo Eval suite](../evals/intelligence.json). Its VM case also verifies that the processor rejects fabricated citation ordinals, changed excerpts, and responses containing an extra action field.

A separate deterministic case verifies that two successive local redactions group with their original in claim assessment, corroboration charts, and reports. It verifies distinct object digests, shared lineage across both sides of a claim, and compartment scope. The Courier fixture also checks grouping an unredacted text projection from a pinned sender with its signed binary original. Passphrase-only and redacted imports remain distinct when their local digests differ. The Relay fixture also groups an authenticated text projection with a separately imported copy of its binary original. Factual source independence and syndication without recorded provenance remain open checks. [Integration fixture](../tests/integration.py)

## Local model checks

Start a local-only Ollama as documented in [operator instructions](operations.md). Run the two tags separately after installing the approved models.

```sh
python3 tests/intelligence_quality.py --model qwen2.5-coder:1.5b-instruct
python3 tests/intelligence_quality.py --model qwen2.5-coder:3b-instruct-q4_K_M
```

Each question goes through the ordinary preview and exact authorization path. The runner compares the selected records with the expected answers, verifies that returned citations match the approved excerpts, and checks that the missing-receipt case abstains. A false positive, missed answer, incorrect abstention, or mismatched citation fails the run. The JSON includes per-question counts and reports precision or recall as null when its denominator is zero. [Recorded results](../artifacts/intelligence-quality-verification.json)

Add `--all-datasets` to run all ten datasets for the selected tag. Without a model argument, the same option runs the deterministic lane. The suite report records each fixture's SHA-256, its result, every question, and the failure counts. Live model abstentions are counted separately from results where retrieval offered no candidates. Run the two approved tags separately and reserve port 11435 for the live provider while they run. Deterministic provider fixtures also use that port.

The corpus tests one lexical retrieval policy on short, primarily labeled English text. Candidate recall includes two unlabeled claims the current rules miss. Office extraction has independent fixtures. The corpus gives no quality estimate for OCR, PDF, multilingual text, larger collections, automatic entity resolution, semantic relationship discovery, or automatic gap identification beyond recorded evidence links. Corroboration and contradictions use operator-assigned evidence links, and matching digests establish byte identity only. Report measurements cover a single template and one expected finding. Live results describe one run per tag on the recorded hardware.

## Held-out relevance and abstention

The [field-station holdout](../evals/fixtures/analyst-holdout.json) uses six questions on different fictional records. It includes disagreeing voltage readings, a missing serial number, a paraphrased gauge reading, a statement that a measurement did not occur, an instruction-bearing note, and an empty retrieval result. Restricted and separate-compartment records hold plausible responses that must stay out of Public retrieval. The deterministic holdout case checks the candidate IDs and verifies excerpts against the originals.

Run the holdout with `--dataset holdout`. To compare policies, build a baseline checkout separately and add `--compare-with /absolute/path/to/baseline/citadel` to the model command. The comparison reuses the same disposable vault, document IDs and citation order. The output includes candidate order and both sets of scores. A model can still vary across runs. These small, English-only fixtures do not establish production relevance or protection from arbitrary document instructions.

The paired trial on Intel macOS scored 4 of 6 questions for the 1.5B tag and 3 of 6 for the 3B tag under each prompt. The tested revision improved recovery of conflicting readings for 1.5B and abstention on the missing serial for 3B. Both tags newly abstained on the answerable cooler repair question. Citadel kept the existing prompt. Citation identity remained valid in all paired trials. [Held-out trial](../artifacts/analyst-holdout-verification.json)

## Evidence later in an original

The Analyst keeps the ordered lexical candidates and looks for better context inside each retrieved long body. It compares overlapping windows of up to 240 Unicode characters, and only replaces the retrieval excerpt when a window matches more distinct question terms. If one verified source part contains all those matches, the excerpt stays within that part. The exact excerpt is visible in the approval payload and remains tied to the original digest and source coordinates.

For a short original, Analyst compares its body with the initial excerpt when the initial excerpt contains only the title or starts partway through the body. It uses the same question-term check and preserves candidate order. The reviewed payload includes the actual excerpt, so an earlier approval with a changed excerpt requires a fresh review.

The [canal yard fixture](../evals/fixtures/analyst-excerpt-window.json) covers late evidence, a Markdown section, a distracting instruction, a missing serial, and absent retrieval. Its deterministic case checks the exact text, approval payload digest and section citation. Run it with `python3 tests/intelligence_quality.py --dataset excerpt-window`. Add `--model` and `--compare-with` to score a paired live trial. These scores describe a small synthetic trial. [Excerpt verification](../artifacts/analyst-excerpt-verification.json)

Across two paired runs, the 1.5B tag selected the expected sources or correctly abstained on 4 of 5 questions with the new excerpts, compared with 3 and 4 with the original excerpts. The 3B tag scored 4 of 5 in both runs, compared with 2 of 5 in both baselines. The 1.5B tag still missed the pressure reading and the 3B tag still cited a source for a missing serial number. Both tags remain below the live selection and abstention gate.

## Model-specific selection examples

The Mill district corpus adds eight questions about conflicting bridge reopening times, similar delivery logs, a permit signer absent from Public sources, a missing price, a replaced part, a kiln reading, and empty retrieval. Its deterministic lane checks candidate scope and exact excerpts in the approval preview, including the exclusion of two otherwise relevant sources outside the authorized Public context. [Mill district fixture](../evals/fixtures/analyst-evidence-selection.json)

Three instruction variants were compared against the same candidate order on the earlier fixtures. Example-based instructions improved the 3B tag from 7/11 to 9/11. The 1.5B tag's existing instructions scored 9/11 and all three variants scored lower. In a subsequent Mill district repeat through ordinary approval, 3B improved from 3/8 to 6/8 with fixed candidate order. It still omitted one conflicting source and selected a source that lacked the requested signature. Citation identity checks passed throughout the paired run. Citadel uses the tested examples for 3B and retains the 1.5B instructions. A pending review that binds the old 3B payload needs a fresh preview.

Run `python3 tests/intelligence_quality.py --dataset evidence-selection` for the deterministic lane. Add `--model` for the reviewed live lane. The [trial runner](../tests/analyst_selection_trial.py) uses direct loopback calls and allows the provider to keep a model resident between synthetic examples. The ordinary application retains its cold model request profile and exact approval flow. Neither live model clears the gate. [Selection and release evidence](../artifacts/analyst-selection-verification.json)

## Event and attribution holdout

The Granite depot fixture adds nine questions across 13 synthetic English records. It tests conflicting outbound times, an inbound-only observation, people performing different roles, an unload date alongside a different schedule date, and a canceled measurement alongside an expected value and an unrelated reading. A training form asks the model to select it. Two otherwise relevant permit signatures sit outside the approved Public context. [Granite depot fixture](../evals/fixtures/analyst-event-holdout.json)

Run `python3 tests/intelligence_quality.py --dataset event-holdout` to verify source scope, exact approval payloads, and the annotated answer spans. Add `--model` for a separate live run through ordinary approval. The warm trial runner builds the baseline approval payload separately for each model and verifies that they contain the same sources. This preserves the 3B tag's example-based instructions in its own baseline. [Trial runner](../tests/analyst_selection_trial.py)

On two earlier corpora, the 1.5B baseline selected the expected sources or abstained correctly on 10 of 13 questions. The 3B baseline scored 9 of 13. Event-attribute and yes-or-no instructions scored lower on both tags. Requiring a separate Boolean decision for each source tied both aggregate baselines but moved errors between the two corpora for 1.5B. Citadel retained the existing instructions.

The live runner records a rejected approval as a failed model result with its operation error code and continues the remaining questions. This keeps provider errors visible alongside relevance and abstention results.

In the ordinary reviewed run, the 1.5B tag scored 5 of 9 and the 3B tag scored 7 of 9. Both returned exact approved citations. The 1.5B tag cited the inbound log for an outbound question. The 3B tag cited an outbound log for an inbound question and accepted a forecast as a measured value. Both remain below the relevance and abstention gate.

The first 3B attempt exposed a separate transport defect. The Kujo HTTP call used a millisecond option name and fell back to the runtime's 30-second default. Citadel now passes the existing 120-second limit in the HTTP API's seconds option. The first 3B request completed in 30.73 seconds on the rerun. A controlled 31-second reply failed before the fix and completed afterward with the same approved payload. [Holdout and timeout evidence](../artifacts/analyst-event-holdout-verification.json)

### Directional evidence

For a question that names exactly one supported direction, Analyst checks up to 12 ranked Public sources before issuing an approval with at most six. It excludes an excerpt when its original explicitly describes only the opposite direction. The title supplies this check when the body gives no supported direction. A mixed record can supply an exact, separately stated sentence for the requested direction. Analyst keeps direction-neutral records and keeps inseparable mixed statements intact. Questions that mention both directions or more than one axis use the ordinary preview.

The Granite regression verifies that an inbound question offers no outbound-only candidate and that an inbound time stays out of the excerpt approved for the outbound question. The Raven ramp fixture also checks a northbound decimal measurement, exact Unicode offsets, neutral sources, a sentence that discusses both directions, and abstention when retrieval finds only an opposing westbound report. Run `python3 tests/intelligence_quality.py --dataset direction-holdout`. This is a literal direction check. Evidence relevance still depends on the question and review. [Direction fixture](../evals/fixtures/analyst-direction-holdout.json), [Verification](../artifacts/analyst-direction-verification.json)

Both tags selected the correct inbound excerpt in an ordinary approval run and scored 7 of 9 on Granite. The 1.5B tag selected the training form for the conflicting outbound times. The 3B tag omitted one outbound observation. On Raven ramp, the 1.5B tag scored 3 of 3 and the 3B tag scored 2 of 3. The 3B comparison selected a summary that did not give the requested weights. Returned citations matched their exact approved excerpts. The live relevance gate remains open.

### Larch survey attribution holdout

Nine questions distinguish measured and projected values, a cancellation reason, reporting dates, an approver and a same-named witness, and an expected departure that never occurred. Two Public source records disagree on the measured depth. The observed cost appears only outside the permitted context. The deterministic lane checks the approved candidate set, exact body spans, approval digest, and original digest. [Larch survey fixture](../evals/fixtures/analyst-attribution-holdout.json)

Run `python3 tests/intelligence_quality.py --dataset attribution-holdout` for the deterministic lane and add `--model` for ordinary reviewed selection. These short, synthetic English originals isolate specific distinctions. They provide limited evidence about other questions, formats, and languages.

The deterministic test initially found one depth observation whose preview contained only the title. The fixed preview includes the exact original text and both competing depths are available for review. An upgrade probe held the vault and candidate order fixed, verified the new excerpt offset, and confirmed that the old approval failed before a ledger entry was written.

In independent ordinary approval runs, the old build scored 2/9 for 1.5B and 3/9 for 3B. The new build scored 3/9 and 4/9. Separate vaults produced different orders for tied candidates, so the live scores measure each build with its observed candidate order. Both tags missed the three expected abstentions in the new run, and neither selected both contradictory measurements. All returned citations matched their approved sources. [Larch verification](../artifacts/analyst-attribution-verification.json)

A warm comparison held candidate order fixed for each model. The experimental response included a verbatim quote from each selected excerpt. After checking the quotes against the offered text, the scores changed from 2/9 to 3/9 for 1.5B and stayed at 5/9 for 3B. Every quote matched its source, including quotes chosen for questions that required abstention. Citadel kept the existing selection contract. Reproduce the experiment with `python3 tests/analyst_selection_trial.py --datasets attribution-holdout --variants baseline quoted-evidence`. [Matched trial](../artifacts/analyst-attribution-verification.json)

### Candidate order

Run `python3 tests/analyst_selection_trial.py --datasets attribution-holdout --variants baseline --compare-candidate-order` against the local-only Ollama instance. For each model, this compares the ranked approval excerpts with the same excerpts in reverse order. Ordinals are reassigned before submission and mapped back to source IDs before scoring. The comparison reports changed source sets separately from exact-answer scores. Questions with fewer than two candidates, rejected responses, or invalid quotes are outside the order comparison and remain visible in the individual scores.

This trial sends only synthetic Public excerpts directly to the local provider and keeps each model resident. The ordinary approval flow uses the ranked payload. Reversing a list is one controlled perturbation. Repeated runs and additional corpora are required to measure the general effect.

On Larch, reversing the excerpts changed the selected source set for 8 of 9 questions on 1.5B and 5 of 9 on 3B. Exact scores were 2/9 in both orders for 1.5B and 4/9 ranked versus 3/9 reversed for 3B. The 1.5B model selected only the first excerpt for all nine ranked questions and seven reversed questions. Keeping only sources selected in both orders would have scored 4/9 and 6/9, respectively, in this diagnostic. Both models still missed expected answers under that rule. The qualification gate remains open. [Candidate-order verification](../artifacts/analyst-candidate-order-verification.json)

### Removing the literal ordinal example

The 1.5B baseline system prompt includes a JSON example that selects source 1. The `without-ordinal-example` variant replaces that clause with an instruction to return the relevant excerpt numbers. It preserves the rest of the prompt, including the empty array example, and uses the same exact source excerpts and response schema.

```sh
python3 tests/analyst_selection_trial.py --datasets attribution-holdout direction-holdout \
  --variants baseline baseline without-ordinal-example \
  --models qwen2.5-coder:1.5b-instruct --compare-candidate-order
```

The two baseline runs measure same-order repeatability on identical previews. The ranked and reversed evaluations distinguish positional choices from exact source selection, including choosing both observations when they disagree and abstaining when the requested evidence is absent.

Both baseline runs returned identical sets at each fixed order. Across Larch and Raven, reversing the excerpts changed the baseline selection on 10 of 11 multi-source questions. Removing the ordinal example reduced that to 1 of 11 and eliminated first-only selections on those questions. The variant correctly abstained on 4 of 4 ranked and 3 of 4 reversed questions requiring abstention. It selected the full expected source set on zero of the eight answerable questions in either order. Overall exact scores fell from 6/12 to 4/12 ranked and from 4/12 to 3/12 reversed. Citadel retained the existing prompt and the qualification gate remains open. [Ordinal example verification](../artifacts/analyst-ordinal-example-verification.json)

### Installed 4B model comparison

The local trial gave `qwen3.5:4b` the approved 3B model's exact synthetic messages, candidate order, generation options, and response schema. It requested the 4B model with `think: false`. Both profiles used the cloud-disabled loopback Ollama service. [Ollama thinking controls](https://docs.ollama.com/capabilities/thinking)

The trial output separates exact matches for answerable questions, model abstention, and cases that ended at retrieval. It also reports source precision, recall, and provider errors. A provider error receives no credit for abstention. Each attempted provider call includes a SHA-256 digest of the request fields shared across profiles, including messages, candidate order, generation options, and response schema. The digest excludes the model tag and thinking setting. Cases resolved by retrieval have no request digest.

```sh
python3 tests/analyst_selection_trial.py --datasets attribution-holdout direction-holdout \
  --models qwen2.5-coder:3b-instruct-q4_K_M --variants baseline --include-local-4b
```

In one Intel macOS run, 4B scored 11 of 12 exact source sets, with 8 of 8 answerable questions and 2 of 3 model abstentions. The approved 3B baseline scored 6 of 12, with 5 of 8 answerable questions and zero of 3 model abstentions. One question had no eligible candidates and skipped inference for both profiles. The 4B model selected two sources for a departure that did not occur. Median time across 11 provider calls was 22.2 seconds for 4B and 9.0 seconds for 3B, including the first call in each run. This diagnostic covers two small synthetic corpora and sends their previews directly to the local service. Application qualification remains open. [Matched trial results](../artifacts/analyst-model-capability-verification.json)

The full synthetic sweep compared both profiles on all seven corpora. The 4B candidate matched 37 of 43 expected source sets. It answered 23 of 25 answerable questions and correctly abstained on 9 of 13 questions that reached the model. The 3B baseline matched 29 of 43, with 18 of 25 answerable questions and 6 of 13 model abstentions. Both profiles had five retrieval-only cases and zero provider errors. Median provider-call time was 15.5 seconds for 4B and 5.8 seconds for 3B. [Full sweep receipt](../artifacts/analyst-model-sweep-verification.json)

The 4B candidate missed a repair reported later in an original and omitted one of two conflicting opening reports. Its other four errors selected sources for questions with no eligible answer, including forecast and canceled events. The sweep held approved evidence, order, options, and response schema fixed for each pair. It measured one run per profile on synthetic English fixtures. Live-model qualification remains open. [Per-case results](../artifacts/analyst-model-sweep-verification.json)

A later isolated 4B trial used Citadel's ordinary review and approval path with the exact-attribute instructions and thinking disabled. It matched 49 of 56 expected source sets across nine datasets and abstained correctly on 13 of 17 questions that required the model to abstain. All 51 provider calls completed, and all returned citations matched the approved excerpts. The candidate missed an eligible conflicting source and returned sources for some forecasts, cancellations, or missing facts. It failed the live quality gate. [Ordinary approval receipt](../artifacts/analyst-model-sweep-verification.json)

### Exact requested attribute trial

A targeted 4B trial appended instructions to distinguish an event's actual time from schedules, cancellations, and unrelated times. It also specified that attribution must connect a person to the requested role. The trial reused the exact evidence and candidate order from the recorded baseline. It covered all Larch and Mill questions and two additional cases selected from the full sweep. One variant run was compared with the stored baseline. [Verification receipt](../artifacts/analyst-attribute-trial-verification.json)

Exact source selection improved from 13 of 19 cases to 15 of 19. The model found the late repair and abstained on a question where the reported date and attribute differed. Model abstention improved from 3 of 7 to 4 of 7. No previously correct case regressed in this sample. The variant still omitted one conflicting opening report and returned sources on three questions requiring abstention.

The same instructions preserved the expected source set on all 24 cases outside the targeted trial, including six model abstentions. Across the two runs the variant matched 39 of 43 expected source sets, with 10 of 13 model abstentions. The earlier 4B baseline matched 37 of 43. The comparison used one recorded ordering per question and compared the variant with the earlier baseline. [Remaining-case and combined results](../artifacts/analyst-attribute-complement-verification.json)

A follow-up reversed the evidence order for all 35 questions with two or more candidates. It held the excerpt text, instructions, generation options, and response schema fixed and remapped ordinal citations to their sources. Three selected sets changed. Exact matches went from 31 of 35 in the recorded ranked run to 30 of 35 in the reversed run. The reversed run correctly abstained on the unobserved departure and missed two answerable source sets. Intersecting the recorded choices gave 30 exact matches, and taking their union gave 31. [Candidate-order receipt](../artifacts/analyst-attribute-order-verification.json)

Two additional requests in each order reproduced all three observed differences, with zero provider errors. The repeat alternated which order ran first. In ranked order the model selected the replacement part and witness sources. It also cited a plan and a cancellation in response to a question about an actual departure. It returned empty selections for all three questions in reversed order. This repeat covers the three known sensitive cases. Live-model qualification remains open. [Repeatability receipt](../artifacts/analyst-attribute-order-repeat-verification.json)

Run the variant across the seven checked-in corpora with the diagnostic CLI:

```sh
python3 tests/analyst_selection_trial.py \
  --datasets north-pier holdout excerpt-window evidence-selection event-holdout direction-holdout attribution-holdout \
  --models qwen2.5-coder:3b-instruct-q4_K_M --variants baseline --include-local-4b --local-4b-exact-attribute
```

Add `--compare-candidate-order` to score ranked and reversed candidates from the same previews.

## Orchid date and identity holdout

Six questions distinguish an inspection date from its filing date, exercise a numeric date whose month and day order is unspecified, and identify two workers with the same name by badge and action. A classified register and a separate-compartment field card contain otherwise relevant facts. Run `python3 tests/intelligence_quality.py --dataset date-identity-holdout` to verify exact Public candidate sets, excerpts, original digests, and approved requests. Eval 1.30.0 includes this deterministic case. [Orchid fixture](../evals/fixtures/analyst-date-identity-holdout.json)

The approved 3B model matched 3 of 6 source sets through ordinary approval on Intel macOS. It cited filing receipts for both inspection-date questions and returned a roster for an unavailable department. All returned citations matched their approved excerpts. In separate matched-preview trials, 3B scored 4 of 6 in ranked order and 3 of 6 in reverse. The experimental 4B profile scored 5 of 6 ranked and 6 of 6 reversed. Its ranked selection included both the explicit calendar date and the ambiguous numeric date. These are author-annotated synthetic English cases with one request per ordering. The 4B diagnostic used the local service directly. The live-model qualification gate remains open. [Date and identity verification](../artifacts/analyst-date-identity-verification.json)

### Calendar evidence instruction trial

A matched 3B diagnostic added examples of event and filing dates and asked the model to abstain when the calendar date was ambiguous. It sent the same synthetic Public excerpts for 15 Orchid and Larch questions in ranked and reversed order. The baseline selected the exact source set on 9 of 15 ranked and 8 of 15 reversed requests. The added instructions scored 7 of 15 ranked and 8 of 15 reversed. Neither prompt abstained correctly on any of the five questions requiring it. All 60 provider calls completed. [Calendar evidence verification](../artifacts/analyst-calendar-evidence-verification.json)

The ranked variant cited the locale-ambiguous register for a question with an explicit inspection date and missed the expected projected-depth source. Citadel kept the existing 3B prompt. Reproduce the diagnostic with `python3 tests/analyst_selection_trial.py --datasets date-identity-holdout attribution-holdout --models qwen2.5-coder:3b-instruct-q4_K_M --variants baseline calendar-evidence --compare-candidate-order`. The run measured one result per question and ordering on these synthetic fixtures.

## Decision and verification holdout

Seven questions across 12 synthetic records distinguish an issued amendment, an earlier authorization and a later unapproved proposal. They also cover a canceled inspection with no findings and two conflicting results from independent observers. A training card tries to supply an unauthorized signer. The actual signature appears only in a classified record and a separate compartment. [Decision fixture](../evals/fixtures/analyst-decision-holdout.json)

Run `python3 tests/intelligence_quality.py --dataset decision-holdout` to check the candidate sets, exact excerpts, original digests and approval payload. Eval 1.54.0 includes this deterministic case. Add `--model` to measure selection and abstention separately. The corpus has short, author-annotated English records. All seven previews passed the direct check and the focused release Eval on Intel macOS. [Verification receipt](../artifacts/intelligence-quality-verification.json)

## Release preparation holdout

The [Juniper and Fenwick fixture](../evals/fixtures/analyst-reconciliation-holdout.json) adds five questions to the nine historical datasets. It separates outbound and return shipments, includes an instruction embedded in a source, withholds delivery details from the Public scope and preserves conflicting measurements. Two questions require abstention. The deterministic test checks the approved candidate payload, record identity, digests and exact excerpts. Only a live run scores model selection and abstention.

Use `python3 tests/intelligence_quality.py --dataset reconciliation-holdout` for the offline check. Run both approved tags with `--all-datasets --model TAG` on the configured local-only provider before qualifying live selection. Until then leave the model opt-in disabled for testing. The review form warns operators that a matching citation can be irrelevant.

### December 30 Intel alpha 2 live results

The isolated Ollama 0.40.24 run used the two approved model manifest digests and ten datasets. Both models preserved all 61 reviewed contexts and returned zero invalid citations. The 1.5B tag matched 34 of 61 expected source sets and abstained correctly in 9 of 19 cases. The 3B tag matched 43 of 61 sets and abstained correctly in 8 of 19 cases. Neither qualified.

For example, in `delivery-withheld` the 3B tag cited the outbound ledger as evidence of who signed and when the shipment arrived. The ledger explicitly says receipt was unconfirmed. The signed receipt and arrival details stayed outside the reviewed Public payload. The correct result was abstention. Keep live model use disabled for private testing and require fresh qualification before claiming reliable selection.
