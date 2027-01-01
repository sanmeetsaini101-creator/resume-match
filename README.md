# Resume Match

Upload a resume PDF and paste a job posting, for any field (nursing, accounting, trades, teaching, software...). Resume Match lists the posting's requirements, shows which ones your resume gives evidence for (with the exact lines highlighted), flags missing mandatory items such as a licence, scores the match, and suggests honest ways to tailor the resume.

Built serverless on AWS: Amazon Bedrock (Claude Haiku 4.5), Step Functions, Lambda, S3, DynamoDB, API Gateway and CloudFront.

## How it avoids making things up

The AI never decides the score, and nothing it claims is shown without being checked.

1. **Requirements** come from the posting, and each must include a quote from the posting. Requirements whose quote isn't in the posting are dropped.
2. **Evidence** for each requirement must be a quote from the resume. The code checks every quote against the resume text; if none can be found, the requirement counts as *not shown*, whatever the AI said.
3. **The score** is a fixed formula in Python: required items count 3×, preferred 1×; met = 1, partly = 0.5. A missing mandatory item (like a nursing registration) caps the score at 40.
4. **Suggestions** that point at a resume line must quote it exactly, and a reworded line can't introduce numbers that aren't in the resume.
5. **Structured outputs:** Bedrock guarantees every AI response matches a JSON schema, so there's no fragile text parsing.

The same resume and posting always get the same result: results are cached by a hash of both texts, the model version and the prompt version.

## Architecture

```mermaid
flowchart LR
  B[Browser<br/>CloudFront + S3 page] -- 1. POST /analyses --> API[API Gateway + Lambda<br/>validate, rate-limit]
  API -- presigned POST --> B
  B -- 2. upload PDF --> S3[(S3 uploads<br/>deleted after analysis)]
  S3 -- Object Created --> EB[EventBridge] --> SF
  subgraph SF [Step Functions workflow]
    L[Load PDF + cache check] --> R[Extract requirements<br/>Bedrock] --> A[Assess resume<br/>Bedrock + quote check] --> S[Score<br/>plain Python] --> G[Suggestions<br/>Bedrock + checks] --> F[Save result]
  end
  F --> D[(DynamoDB<br/>results expire in 7 days)]
  B -- 3. GET /analyses/id polling --> API --> D
```

| Concern | How it's handled |
|---|---|
| Hallucinated evidence or requirements | Quote verification in code (`evidence.py`), downgrades and drops counted in `diagnostics` |
| Score consistency | Deterministic formula (`scoring.py`) + result cache |
| Malformed AI output | Bedrock structured outputs + code checks for limits the schema can't express |
| Throttling / slow model | Step Functions retries `RetryableModelError` with jittered backoff; SDK retries off so a slow call can't overrun the Lambda timeout |
| Duplicate S3 events | Conditional DynamoDB write: only the first event moves `AWAITING_UPLOAD → PROCESSING` |
| Bad PDFs (scanned, encrypted, not a PDF) | Clear message to the user; recorded as a user problem, not an operational failure |
| Privacy | PDF deleted right after analysis (1-day lifecycle rule as a backup), job text removed on completion, results expire after 7 days, workflow logs exclude execution data, client IPs stored only as salted hashes |
| Cost / abuse on a public demo | Per-route API throttling, daily global cap and per-IP daily cap (template parameters), 5 MB / 6 page / 20,000 character limits |
| Fairness | The model is told not to extract requirements about age, gender, race, religion, disability, health, family status, citizenship or immigration status |
| Prompt injection in uploaded documents | Documents are wrapped and marked as untrusted data; because scores come from verified quotes, injected text can't award points it doesn't contain |

## Before you deploy (one time per AWS account)

1. **Install:** AWS CLI v2 (configured with an admin-level user), AWS SAM CLI, Python 3.13.
2. **Pick a region.** `ca-central-1` (Canada) works with the default `us.` inference profile: data at rest stays in Canada, and model processing can run in Canada or US regions. Run `aws configure set region ca-central-1`.
3. **Anthropic first-time-use form:** in the Amazon Bedrock console open **Model catalog → Claude Haiku 4.5** and submit the use-case details. Access is granted right after submitting.
4. **Make the first model call yourself (step 1 below).** The first call to a third-party model in an account starts an AWS Marketplace subscription, which needs `aws-marketplace:Subscribe` and related permissions. Your admin credentials have them; the Lambda roles deliberately don't.

## 1. Run it locally first (no deployment)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
python samples/generate_samples.py                  # fictional resumes + postings in 5 fields
cd src && python -m resume_match --resume ../samples/resumes/nurse_rpn.pdf --job ../samples/jobs/rpn_ltc.txt
```

Then try your own resume with a real posting saved as a `.txt` file. The very first call can take up to about 90 seconds while Bedrock prepares each new response schema; later calls are fast.

If you see `SERVICE_NOT_CONFIGURED`, step 3 or 4 above isn't done yet (or the region doesn't support the inference profile).

## 2. Evaluate on the sample cases

```bash
python evals/run_eval.py --repeat 2
```

Six cases check real model behaviour: a strong nursing match, a support worker missing the mandatory nursing registration (must be capped at 40), an accountant where the CPA is only *preferred* (must not be a dealbreaker), a teacher moving into corporate training, a retail supervisor missing a required driver's licence, and a cloud engineer applying for an AI engineer role. `--repeat 2` also reports how much the score moves between runs. Token usage is printed so you can work out cost from the [Bedrock pricing page](https://aws.amazon.com/bedrock/pricing/).

The latest evaluation passed all 6/6 cases, with identical scores across repeat runs. Observed model cost was about US$0.01 per analysis; actual cost varies with input size and model pricing.

## 3. Deploy

```bash
sam build
sam deploy --guided --stack-name resume-match      # accept the defaults, or set DailyAnalysisLimit etc.
scripts/deploy_web.sh resume-match                 # uploads the page and prints its URL
```

Open the printed URL.

To remove everything later, empty the two buckets (CloudFormation can't delete buckets that still contain files), then delete the stack:

```bash
aws s3 rm "s3://$(aws cloudformation describe-stacks --stack-name resume-match --query "Stacks[0].Outputs[?OutputKey=='SiteBucketName'].OutputValue" --output text)" --recursive
sam delete --stack-name resume-match
```

The uploads bucket is normally already empty, because resumes are deleted after each analysis. If `sam delete` reports it isn't, empty it the same way from the S3 console.

Template parameters: `InferenceProfileId` / `FoundationModelId` (model), `DailyAnalysisLimit` (default 50), `PerIpDailyLimit` (default 5).

## Tests

```bash
pytest -q                     # 74 tests, no AWS account needed
cfn-lint template.yaml
npx asl-validator --json-path statemachine/analysis.asl.json
```

The tests cover PDF edge cases (scanned, encrypted, owner-password-only, too many pages), quote verification, the scoring formula, schema compliance with Bedrock's documented limits, the exact Bedrock request (validated against the real API model with botocore's Stubber), every hallucination check, the Lambda handlers against emulated DynamoDB and S3 (moto), duplicate events, caching, rate limits, error translation, and the state machine's wiring.

## Project layout

```
src/resume_match/   core library: pdf_text, evidence, scoring, schemas, prompts, llm, pipeline, cli
src/handlers/       Lambda entry points (api.py, steps.py)
statemachine/       Step Functions definition
template.yaml       all infrastructure (SAM)
web/                the page (no frameworks, no third-party scripts)
samples/ evals/     fictional test data and the evaluation runner
tests/              unit and integration tests
DESIGN.md           decisions, trade-offs and the facts they rest on
```

## Known limitations

- Scanned (image-only) PDFs are rejected; adding Amazon Textract would handle them.
- Text-based PDFs with unusual layouts (multi-column, text boxes) can extract out of order; quotes that span a broken line may then fail verification and be counted as not shown, so errors lean toward under-crediting.
- The tool can't judge portfolios, writing samples or anything not written in the resume.
- Hidden text in a PDF (for example white keywords) is read like normal text.
- The score reflects what the resume *shows*, not the person's actual ability. It's a tailoring aid, not a hiring decision.
- Reword suggestions can occasionally add phrases not in the original line; only invented numbers are filtered so far.
