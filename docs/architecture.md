# Cloud architecture and cost estimate

This is the design proposal for running the survey in production on AWS. It covers the edge and routing, the compute, and the data store, and gives an itemised monthly cost. The demo itself runs in a Codespace, as the brief allows. This page shows how the same app would run for real.

## Summary

- Everything runs in one UK region, **eu-west-2 (London)**. No resource and no data is stored outside the UK.
- Every tier runs across at least 2 availability zones (separate data centres in London), so losing one zone doesn't stop the survey.
- Nothing is serverful. There is no VPC, no NAT gateway and no server to patch.
- The estimated cost is **about $13 (about £10) a month**, which is about 2% of the £500 budget.
- Including the 12 months the data must be kept after the survey closes, the **whole project costs about £11**.

## Diagram

```mermaid
flowchart LR
    participant_user["Participant<br/>(browser, in the UK)"]

    subgraph aws["AWS, eu-west-2 (London), across 2+ availability zones"]
        subgraph edge["Edge and routing"]
            r53["Route 53<br/>DNS for the survey's address"]
            waf["AWS WAF (regional)<br/>UK-only geo rule<br/>sign-in rate limit<br/>AWS managed core rules"]
            apigw["API Gateway<br/>regional REST API<br/>HTTPS with an ACM certificate"]
        end

        subgraph compute["Compute"]
            lambda["AWS Lambda<br/>Flask app, Python, arm64, 512 MB<br/>1 provisioned-concurrency instance"]
            ssm["SSM Parameter Store<br/>FLASK_SECRET_KEY and settings"]
        end

        subgraph data["Data store"]
            ddb[("DynamoDB, on-demand<br/>participants table<br/>point-in-time recovery<br/>TTL deletes after 12 months<br/>encrypted at rest")]
            s3[("S3 bucket<br/>exports for analysis")]
        end

        subgraph ops["Monitoring and audit"]
            cw["CloudWatch Logs<br/>app, API and WAF logs<br/>kept 12 months"]
            alarms["CloudWatch alarms<br/>errors, throttles, blocked requests"]
        end
    end

    cdn["ONS Design System CDN<br/>CSS, JavaScript, fonts"]

    participant_user -->|"DNS lookup"| r53
    participant_user -->|"HTTPS"| waf
    waf -->|"allowed requests"| apigw
    apigw --> lambda
    lambda -->|"read and update<br/>one participant item"| ddb
    lambda -.->|"read at start-up"| ssm
    ddb -.->|"export, run by an analyst"| s3
    waf -.-> cw
    apigw -.-> cw
    lambda -.-> cw
    cw -.-> alarms
    participant_user -->|"page assets"| cdn
```

## How each tier works

### Edge and routing

- **Route 53** points the survey's web address at API Gateway. **AWS Certificate Manager** gives the free HTTPS certificate.
- **AWS WAF** sits in front of API Gateway. We use a *regional* web ACL in eu-west-2 instead of CloudFront, so the request path stays in London. It has 3 rules:
  1. **UK only:** block any request whose source country isn't GB.
  2. **Sign-in rate limit:** a rate-based rule on `POST /sign-in`, for example at most 10 attempts per IP address in 5 minutes. With 12-character codes (about 59 bits), this makes guessing a code impossible in practice.
  3. **AWS managed core rule set:** blocks common attacks, such as SQL injection and bad bots.
- **API Gateway (regional REST API)** receives HTTPS requests and passes them to Lambda. We use the REST type, not the cheaper HTTP API type, because only REST APIs can have a WAF attached.

### Compute

- **AWS Lambda** runs the existing Flask app unchanged, through a small adapter (for example the AWS Lambda Web Adapter or `apig-wsgi`). Lambda runs functions across several availability zones in the region by itself.
- **1 provisioned-concurrency instance** keeps one copy of the app warm, so the first participant of the day doesn't wait for a cold start. If more people arrive at once, Lambda starts more copies automatically.
- **Peak traffic:** the brief expects about 30% of the 1,000 participants in the first hour. That's about 300 people in an hour, or a few requests a second at most, which one or two instances can handle. A reserved concurrency limit of 20 stops runaway costs if something goes wrong.
- **arm64 (Graviton)** is about 20% cheaper than x86, and the app is pure Python, so it runs on it without changes.
- **SSM Parameter Store** holds `FLASK_SECRET_KEY` and the `FLASK_*` settings, so no secrets are in the code or the repo. Standard parameters are free.

Lambda isn't in a VPC. DynamoDB, SSM and CloudWatch are AWS services that Lambda reaches over HTTPS with its IAM role, so there's no NAT gateway to pay for.

### Data store

- **DynamoDB, on-demand mode.** One item per participant: a random `id`, the `code_hash`, the answers `q1` to `q4`, and a `status`. Sign-in looks up `code_hash` through an index. The "only while the survey is open" rules in `survey/responses.py` become DynamoDB conditional updates.
- **Multi-zone:** DynamoDB stores every table across 3 availability zones in London automatically.
- **Backups:** point-in-time recovery lets us restore the table to any second in the last 35 days.
- **Encryption:** data is encrypted at rest by default, and all traffic uses HTTPS.
- **Retention:** each item has a `delete_after` attribute, set to the survey's end date plus 12 months. DynamoDB's TTL feature deletes items free of charge once that date passes. Point-in-time backups can hold a copy for up to 35 days after that.
- **Exports:** an analyst runs DynamoDB's built-in "export to S3" into a bucket in eu-west-2, or a short script that writes a CSV. The app has no export feature, as the requirements ask.

### Access, monitoring and audit

- **Least privilege:** the Lambda role may only read and update items in the participants table and read its own parameters. Alice and Bob, the stakeholders, get no IAM access to DynamoDB, the S3 bucket or the logs.
- **Audit log:** API Gateway access logs and WAF logs go to **CloudWatch Logs** and are kept for 12 months. They record which pages were visited and when. The app never logs access codes.
- **Admin controls:** an administrator closes the survey at once by setting `FLASK_SURVEY_OPEN=false`, and revokes a leaked code by setting that participant's status to `revoked`.
- **Alarms:** CloudWatch alarms warn on Lambda errors, throttling and a spike in WAF blocks.

## Monthly cost estimate

These assumptions apply to all the figures:

- 1 month of running (730 hours), 1,000 participants.
- About 100,000 requests a month. That's about 40 per participant, with lots of room for retries and blocked bots.
- Each request runs for about 200 ms at 512 MB.
- Prices are AWS's published on-demand prices for eu-west-2 in US dollars. The pound figure uses $1 = £0.75.
- No AWS free tier is counted, so the figures still hold in an account that has used it up.

| Tier | Service | What we pay for | Monthly cost (USD) |
|---|---|---|---|
| Edge | AWS WAF | 1 protected resource (the API stage), $0.01 an hour | $7.30 |
| Edge | AWS WAF | 0.1 million inspected requests at $0.60 per million | $0.06 |
| Edge | API Gateway (REST) | 0.1 million requests at $3.50 per million | $0.35 |
| Edge | Route 53 | 1 hosted zone, plus DNS queries | $0.50 |
| Edge | Certificate Manager | Public HTTPS certificate | $0.00 |
| Compute | Lambda provisioned concurrency | 1 instance × 512 MB × 730 hours (1.31 million GB-seconds) at $0.0000033334 per GB-second, arm64 | $4.38 |
| Compute | Lambda duration | 100,000 × 0.2 s × 0.5 GB (10,000 GB-seconds) at the provisioned rate | $0.08 |
| Compute | Lambda requests | 0.1 million at $0.20 per million | $0.02 |
| Compute | SSM Parameter Store | Standard parameters | $0.00 |
| Data | DynamoDB on-demand | About 10,000 writes and 50,000 reads | $0.02 |
| Data | DynamoDB storage and PITR | Under 1 MB of data | $0.01 |
| Data | DynamoDB TTL deletes | Free | $0.00 |
| Data | S3 exports | A few small export files | $0.01 |
| Monitoring | CloudWatch Logs | About 0.3 GB of app and API logs ingested, kept 12 months (WAF logs are included in the WAF price) | $0.18 |
| Monitoring | CloudWatch alarms | 3 standard alarms at $0.10 each | $0.30 |
| Network | Data transfer out | About 3 GB of pages, within AWS's 100 GB free allowance | $0.00 |
| **Total** | | | **about $13.21 (about £9.90)** |

### Whole-project cost

The whole project costs **about $14.50 (about £11)**: one month of running the survey, then 12 months of keeping the data.

After the survey closes, everything except the database and the logs is switched off: the WAF, API Gateway, Lambda and Route 53. Only storage is left to pay for.

| Period | What runs | Cost (USD) |
|---|---|---|
| Survey month | Everything in the table above | $13.21 |
| 12 months after the survey closes | DynamoDB storage and point-in-time recovery (under 1 MB), CloudWatch Logs storage (about 0.3 GB), S3 exports | About $1.30 in total |
| **Whole project** | | **About $14.50 (about £11)** |

At the end of the 12 months, DynamoDB's TTL deletes the participant items, and the table, logs and bucket can be deleted.

### What changes the cost

- **The WAF is over half the bill.** It's a fixed charge, so it costs the same for 1,000 or 100,000 participants. This uses WAF's pricing from 1 February 2027. Until 31 January 2027, it's $5 for the web ACL plus $1 for each of the 3 rules, so about $8 a month instead of $7.36.
- **Provisioned concurrency is the other fixed cost.** Without it the app costs almost nothing, but the first request after a quiet spell could take 1 to 2 seconds. Turning it on only for the survey's first week would save about $3.
- **10 times the traffic** (1 million requests) adds about $4: $3.15 for API Gateway, $0.54 for WAF, and a little for Lambda and DynamoDB.
- **Running for a whole year** at the same traffic would cost about $160 (about £120), still well within the budget.

### Options we ruled out

| Option | Monthly cost | Why not |
|---|---|---|
| RDS PostgreSQL Multi-AZ (db.t4g.micro) | About $30 or more, plus VPC endpoints | Meets the 2-zone rule, but costs more and needs a VPC |
| RDS PostgreSQL Single-AZ | About $16 | Doesn't meet the requirement to replicate across 2 zones |
| S3, one JSON file per response | Pennies | Hard to look up a participant by code, and hard to do the "only once" updates safely |
| CloudFront in front of the app | Similar | Its WAF and edge locations sit outside the London region. A regional WAF keeps everything in the UK |

Check these figures in the [AWS Pricing Calculator](https://calculator.aws/) before you present them, because AWS prices change.
