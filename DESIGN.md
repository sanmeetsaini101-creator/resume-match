# Design notes

Decisions, the alternatives considered, and the facts each one rests on. Facts about AWS were checked against AWS documentation in December 2026; anything marked *verified in code* is covered by a test.

## 1. The model extracts facts; code decides

**Decision:** Three model calls (requirements, assessment, suggestions), each followed by checks in code. The score is never produced by the model.

**Why:** Asking a model for "a score out of 100" gives numbers that drift between runs and can't be explained. Splitting the work lets every number be traced to listed requirements and quoted evidence. It also makes the system testable: everything except the model calls is deterministic and unit-tested with recorded model outputs.

**Alternative:** One large prompt returning everything. Fewer calls and lower latency, but no checkpoints, harder to test, and one bad output ruins the whole result.

## 2. Quote verification as the hallucination guard

**Decision:** Every requirement must quote the posting, and every piece of evidence must quote the resume. `evidence.py` checks quotes on a normalized form (case, punctuation, line breaks and ligatures ignored; word boundaries enforced; `C++`/`C#` kept distinct). Unverified evidence turns *met* into *not met*, and the model's explanation is replaced so it can't contradict the status.

**Why:** It's cheap, deterministic, explainable to a non-technical user ("every highlighted line was found in your resume"), and fails safe: a false negative under-credits the person rather than inventing a qualification.

**Trade-off:** Legitimate inferences ("ran a clinic" implies "scheduling experience") only count as *partially met* if the model can quote supporting text. That's intended.

**Detail found in review:** quotes are verified *before* being shortened for display. Shortening first can cut a word in half and wrongly reject a genuine quote (*verified in code*).

## 3. Bedrock structured outputs

**Decision:** All three calls use the Converse API's `outputConfig.textFormat` with a JSON schema, sent as a JSON string.

**Facts:** Structured outputs became generally available for Claude 4.5 models in February 2026 (AWS What's New). The supported schema subset requires `additionalProperties: false` on every object; doesn't support `minimum`/`maximum`/`minLength`/`maxLength`; allows `minItems` of only 0 or 1; and allows at most 12 optional properties. The first request with a new schema can take up to ~90 seconds while Bedrock compiles it, and compiled schemas are cached for 24 hours (Bedrock user guide).

**Consequences:** All schema properties are required (empty string instead of null); counts and lengths are enforced in `pipeline.py`; `tests/test_schemas.py` fails if a future edit breaks the subset; timeouts are sized for the compile delay. The request shape is validated against the real `bedrock-runtime` service model with botocore's Stubber (*verified in code*). `stopReason: max_tokens` is treated as an error, because truncated JSON may be incomplete.

## 4. Model and region

**Decision:** Claude Haiku 4.5 through the `us.anthropic.claude-haiku-4-5-20251001-v1:0` inference profile; deploy in `ca-central-1`.

**Facts:** Claude Haiku 4.5 must be invoked through a geo or global inference profile; the bare model id isn't supported for on-demand use (model card). Canada (Central) can use the US geo profile, with destinations ca-central-1, us-east-1, us-east-2 and us-west-2, or the global profile. The task is extraction and comparison, where a small fast model is enough; the model id is a template parameter, so a larger model is a one-line change.

**IAM:** Three statements, following AWS's documented pattern for cross-region inference: the inference profile in the source region; the foundation model in any region, conditioned on `bedrock:InferenceProfileArn`; and the region-less foundation-model ARN with `aws:RequestedRegion = unspecified`, which only global profiles need.

**Account setup:** Anthropic requires a one-time use-case form per account. The first invocation of a third-party model needs `aws-marketplace:Subscribe` and related permissions; without them the call fails with `AccessDeniedException`. The README has you make the first call with your admin credentials, so the Lambda roles stay least-privilege. The code maps `AccessDeniedException` and `ResourceNotFoundException` to a `SERVICE_NOT_CONFIGURED` error with an actionable detail message.

## 5. Why Step Functions

**Decision:** Upload → EventBridge → Standard workflow of small Lambdas.

**Why:** The analysis takes tens of seconds (longer on a cold schema compile), more than an API request should be held open for. A workflow gives per-step retries with backoff (only on `RetryableModelError`), per-step timeouts, a visual execution history that is useful in the demo, and a clear failure path. It also matches experience I already have with Lambda and Step Functions pipelines.

**Retry budgeting:** botocore's `max_attempts` counts *retries*; `total_max_attempts` includes the first try. The client uses `total_max_attempts: 1`, so one 180-second read fits inside the 300-second Lambda timeout, and Step Functions owns all retries (*verified in code: exactly one HTTP attempt*).

**User errors vs system errors:** A bad PDF ends the execution as *Succeeded (InputRejected)*, so the failure alarm only fires for real problems.

**Idempotency:** EventBridge delivers at least once. A conditional DynamoDB update (`AWAITING_UPLOAD → PROCESSING`) makes duplicate events no-ops (*verified in code*).

## 6. Uploads directly to S3

**Decision:** The API returns a presigned POST; the browser uploads straight to S3. S3 enforces the content type and the 5 MB limit through the policy conditions.

**Found by testing, not assumed:** by default, boto3 builds presigned POST URLs on the global `s3.amazonaws.com` host. New buckets outside us-east-1 can redirect there, and browsers fail cross-origin requests on redirects. In us-east-1 the default also signs with deprecated SigV2. The client is pinned to the regional endpoint with SigV4 (*verified in code*).

## 7. Website security

Private S3 bucket behind CloudFront Origin Access Control; HTTPS only; a strict Content-Security-Policy (`script-src 'self'`, no inline scripts or styles, `connect-src` limited to this region's API Gateway and S3 hosts); no third-party scripts or fonts. All model and user text is rendered with `textContent`, never `innerHTML`. The CSP uses hostname patterns instead of exact resource names, because the API's CORS rule references the CloudFront domain, and naming the API in the CSP would create a CloudFormation dependency cycle (`cfn-lint` caught this).

## 8. Abuse and cost controls

Every analysis costs Bedrock tokens, and the demo link will be public on LinkedIn. Controls: API Gateway throttling per route (POST is strict, GET polling is generous), a daily global cap, a per-IP daily cap (IP stored as a salted hash, expiring after 2 days), and input size limits. Known gap: if the global cap rejects a request, the per-IP counter was already incremented; this is harmless at demo scale. AWS WAF would add bot protection at extra monthly cost.

## 9. Privacy

Resume PDFs are deleted as soon as the analysis finishes or fails, with a 1-day lifecycle rule as a backup. Job text is removed from the record on completion. Results, which include evidence quotes from the resume, expire after 7 days, and the cache uses the same lifetime. Step Functions logging excludes execution data, because it contains resume text.

## Questions an interviewer might ask

- **"What if the model quotes something slightly differently from the PDF?"** Normalization handles formatting differences; different words fail on purpose. The result shows how many items were downgraded (`diagnostics.downgraded_assessments`), and the eval set tracks it.
- **"How do you know the prompts work?"** `evals/run_eval.py` runs six cases across five fields against the real model, with expected outcomes: dealbreakers, score ranges, and statuses for key requirements. `--repeat` measures stability.
- **"How would you scale it?"** Every component is serverless and pay-per-use. The limits are Bedrock quotas (requests and tokens per minute for the inference profile) and the daily caps, which are deliberate.
- **"What would you build next?"** Textract for scanned PDFs, Word file support, a side-by-side "tailored resume" draft that reuses the same verification, and tracking eval scores over time in CI.
