# Sharing this project on LinkedIn

## Before posting

1. Deploy it, and run `python evals/run_eval.py --repeat 2`. Use your real pass count and score spread in the post, not numbers from this file.
2. Record a 60–90 second screen video: paste a posting, upload a resume, show the score, the highlighted evidence and the suggestions. Use a sample resume from `samples/` (fictional people), or blur your own contact details.
3. Take screenshots of the results page, the Step Functions execution graph, and the architecture diagram from the README.
4. Push the code to a public GitHub repo. Before pushing, check that `samconfig.toml` and any `.env` files aren't committed (`.gitignore` excludes them).

## Projects section

**Title:** Resume Match: AI resume-to-job analysis on AWS

**Skills:** Amazon Bedrock · AWS Step Functions · AWS Lambda · Amazon S3 · Amazon DynamoDB · Python · LLM evaluation

**Description (edit to match what you actually measured):**
Built a serverless tool that compares a resume PDF with any job posting, in any field, and shows which requirements the resume gives evidence for. The model extracts requirements and quotes evidence; code then verifies every quote against the documents and calculates the score with a fixed formula, so results can be explained and repeated. Missing mandatory items such as licences are flagged. Built with Bedrock structured outputs (Claude Haiku 4.5), an event-driven Step Functions workflow with retries and idempotency, presigned S3 uploads, and privacy by design (resumes deleted after analysis). Includes 70 automated tests and an evaluation set across five fields.

## Post draft

> I built a tool that tells you how well your resume matches a job posting, and *why*.
>
> Paste a posting, upload a resume, and it lists every requirement, highlights the exact lines in your resume that back each one up, flags missing must-haves (like a nursing registration), and suggests honest edits. It works for any field, not just tech.
>
> The part I'm proudest of: the AI never decides the score. It extracts requirements and quotes evidence, then my code checks every quote against the actual resume and calculates the score with a fixed formula. If the AI "remembers" a certification that isn't there, it doesn't count.
>
> Stack: Amazon Bedrock (Claude Haiku 4.5, structured outputs), Step Functions, Lambda, S3, DynamoDB, CloudFront.
>
> Demo video below; code and design notes on GitHub. Feedback welcome!
>
> #AWS #GenerativeAI #Serverless #Python

## Talking points for interviews

See `DESIGN.md`: each decision has a "why" and the alternative that was considered. The three stories worth knowing well:
1. **Quote verification:** how the code catches invented evidence, and why it fails safe.
2. **Found by testing:** the presigned upload URL used a global S3 host that browsers reject on redirect, and the SDK retry setting counted differently than expected. Both were caught by testing assumptions instead of trusting them.
3. **User errors vs system errors:** a bad PDF is a normal outcome rather than an alarm, and the reason that matters operationally.
