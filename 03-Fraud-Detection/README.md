# Real-Time Financial Fraud Detection

Solution Architecture Report · Muskan Sandhu · December 2026

# 1. Executive summary

The bank's batch fraud system scores transactions hours after they happen. New regulation requires real-time detection, so this report proposes a replacement: an **event-driven, cloud-native microservice platform** that scores every transaction with a machine learning model within a few hundred milliseconds, raises alerts for analysts in real time, and keeps an immutable, replayable record of every transaction for compliance.

The design rests on five decisions:

1. **Apache Kafka (Amazon MSK) as the backbone.** Every step publishes an event to a durable, partitioned log. This decouples services, absorbs bursts, and gives replay for free.
2. **Seven small services, one responsibility each**, running on Kubernetes (Amazon EKS) and scaled on Kafka consumer lag, not only CPU.
3. **A dedicated model-serving tier** called synchronously by the scoring service, so models can be versioned, canaried and scaled independently of business logic.
4. **An immutable archive** (S3 with Object Lock) of every event, plus a replay service, to meet audit and replay requirements and enable recovery.
5. **OpenTelemetry end to end**, with one trace following a transaction across HTTP calls and Kafka hops, and SLOs that alert on what the business cares about: time to decision and time to alert.

| Requirement | How the design meets it |
|---|---|
| Real-time analysis | Streaming pipeline; SLO: 99% of transactions decisioned within 300 ms of ingestion |
| Captured and replayable | Kafka (7-day retention) + S3 Object Lock archive of all topics + Replay Service |
| 1,000 TPS peak | 24 partitions per topic, horizontally scaled consumers, load-tested to 3,000 TPS |
| Elastic scaling | KEDA lag-based autoscaling of pods, Karpenter node autoscaling, scale to a floor off-peak |
| Real-time analyst alerting | Alert Service pushes to a Backend-for-Frontend over WebSocket |
| Observability and alerting | OpenTelemetry, Prometheus, Tempo, Loki/OpenSearch, Grafana, SLO burn-rate alerts |

# 2. From business problems to technical objectives

| Business problem | Technical objective |
|---|---|
| Fraud is found hours late; regulation demands real time | Score each transaction in stream with p99 end-to-end latency < 300 ms |
| Regulators must be able to see exactly what was processed and re-run it | Durable, immutable, ordered capture of every input and output event; deterministic replay with recorded model version |
| Volume spikes (paydays, holidays, year-end) | Sustain 1,000 TPS with 3x headroom; no message loss under back-pressure |
| Peak capacity is expensive to hold all day | Elastic, demand-driven scaling of stateless services; managed, autoscaling data tier |
| Analysts react too slowly | Push high-confidence alerts to a dashboard within 2 s of scoring |
| A failure must not go unnoticed | Golden-signal and business-level metrics, traces, correlated logs, paged SLO alerts |
| Models must improve and stay explainable | Model registry and versioning, reason codes on every score, analyst feedback loop for labels |

Assumptions: transactions arrive from the bank's core banking, card switch and payment hubs; the pipeline returns a hold/release decision asynchronously (the authorisation path itself keeps its existing synchronous rules engine as a first line); the bank runs on AWS (the patterns are cloud-agnostic, section 11 covers the deployment specifics).

# 3. Solution architecture

*Solution architecture: services, topics, stores and analytics. Numbers match the services in section 4.*

```mermaid
flowchart LR
  subgraph SRC[Bank channels]
    CORE[Core banking / card switch / payments]
  end
  subgraph EDGE[Edge]
    APIGW[API Gateway<br/>mTLS, auth, rate limit]
  end
  subgraph MESH[EKS cluster - Istio service mesh, 3 AZs]
    ING[Transaction Ingestion<br/>Service]
    ENR[Feature Enrichment<br/>Service]
    SCO[Fraud Scoring<br/>Service]
    DEC[Decision & Rules<br/>Service]
    ALR[Alert Service]
    CASE[Case Management<br/>Service]
    BFF[Analyst BFF<br/>REST + WebSocket]
    RPL[Replay Service]
    MS[Model Serving<br/>KServe / Triton]
  end
  subgraph BUS[Amazon MSK - Kafka, RF=3]
    T1[(transactions.received)]
    T2[(transactions.enriched)]
    T3[(transactions.scored)]
    T4[(transactions.decisioned)]
    T5[(fraud.alerts)]
    T6[(alerts.reviewed)]
    DLQ[(*.dlq)]
  end
  subgraph DATA[Data stores]
    REDIS[(Redis Cluster<br/>online features + cache)]
    PG[(Aurora PostgreSQL<br/>alerts & cases)]
    S3[(S3 + Object Lock<br/>immutable archive / Iceberg lake)]
  end
  subgraph ANA[Analytics & ML]
    FLINK[Flink - streaming<br/>aggregates & velocity features]
    SM[SageMaker Pipelines<br/>retraining, registry]
    RPT[Athena / QuickSight<br/>compliance reporting]
  end
  UI[Fraud Analyst SPA<br/>React]
  CORE --> APIGW --> ING --> T1 --> ENR --> T2 --> SCO --> T3 --> DEC
  ENR <--> REDIS
  SCO <--> MS
  DEC --> T4
  DEC --> T5 --> ALR --> PG
  ALR -- push --> BFF
  UI <--> BFF
  BFF --> CASE --> PG
  CASE --> T6
  T1 & T2 & T3 & T4 & T5 & T6 -. Kafka Connect S3 sink .-> S3
  T1 --> FLINK --> REDIS
  S3 --> RPT
  S3 --> SM --> MS
  T6 --> SM
  RPL -- read archive --> S3
  RPL -- republish --> BUS
  BFF <--> REDIS
```

The **hot path** runs left to right: Ingestion → Enrichment → Scoring → Decision → Alert → Analyst. Each arrow between services goes through a Kafka topic, so any stage can slow down or restart without losing data or blocking the stage before it. The **cold path** (bottom) archives every topic to S3, feeds compliance reporting and model retraining, and supports replay.

All services run in an Istio service mesh across three Availability Zones. Istio provides mutual TLS between services, consistent retries, timeouts and circuit breaking, traffic splitting for model canaries, and per-request telemetry without code changes.

# 4. Microservice decomposition

| # | Service | Responsibility | Trigger | Input | Output |
|---|---|---|---|---|---|
| 1 | Transaction Ingestion | Single entry point. Validates schema, authenticates the caller, enforces idempotency, stamps `txn_id` and trace context | HTTPS/gRPC call from bank systems | Raw transaction + `Idempotency-Key` | `TransactionReceived`; `202 Accepted` |
| 2 | Feature Enrichment | Adds the features the model needs: customer profile, device and merchant risk, velocity (count/amount in last 1 min, 1 h, 24 h) | `TransactionReceived` | Transaction; features from Redis | `TransactionEnriched` |
| 3 | Fraud Scoring | Calls the model server, attaches score, model version and top reason codes; falls back to a rules-only score if the model is unavailable | `TransactionEnriched` | Feature vector | `TransactionScored` |
| 4 | Decision & Rules | Applies thresholds and business rules (allow-lists, regulatory rules) to turn a score into an action | `TransactionScored` | Score + context | `TransactionDecisioned`; `FraudAlertRaised` when action is HOLD/REVIEW |
| 5 | Alert Service | Persists alerts, de-duplicates per customer, assigns priority, pushes to analysts, pages on critical | `FraudAlertRaised`; `AlertReviewed` (to close) | Alert event | Alert row (Aurora); push to BFF |
| 6 | Case Management | Analyst workflow: assign, investigate, resolve, record outcome | Analyst action via BFF | Review decision | `AlertReviewed`; case row |
| 7 | Audit & Replay | Reads archived events and re-publishes a time range to a `replay.*` topic for audits, backtesting or recovery | Operator/API request | Time range, topics, target | Events on replay topics |
| – | Analyst BFF | API shaped for the analyst UI; aggregates alert, case and customer data; holds WebSocket connections | UI requests; alert pushes | REST, WebSocket | UI view models |

Supporting components: **Flink** computes rolling velocity aggregates from `transactions.received` and writes them to Redis; the **model server** (KServe or NVIDIA Triton) hosts versioned models; **SageMaker Pipelines** retrains from the lake and the analyst labels.

**Why this split.** Each service changes for a different reason and has a different scaling profile. Enrichment is I/O-bound (Redis), scoring is compute-bound (model inference), decision logic changes often as fraud teams tune rules, and the analyst-facing services follow human working hours. Keeping them apart lets each be deployed, scaled and owned separately.

**Coupling.** Services share no databases and never call each other on the hot path; they share only event contracts, governed by a schema registry with backward-compatibility checks. The two deliberate synchronous couplings are listed in section 5.4.

# 5. Event-driven communication

## 5.1 Event catalogue

| Event (topic) | What | When | Why | Publisher | Consumers |
|---|---|---|---|---|---|
| `TransactionReceived` (`transactions.received`) | Validated raw transaction | On ingestion | Start of the pipeline; the legal record of input | Ingestion | Enrichment, Flink, S3 archive |
| `TransactionEnriched` (`transactions.enriched`) | Transaction + feature vector | After enrichment | Scoring must be reproducible from exactly these features | Enrichment | Scoring, archive |
| `TransactionScored` (`transactions.scored`) | Score, model version, reason codes | After inference | Audit of the model's output; drift monitoring | Scoring | Decision, model monitoring, archive |
| `TransactionDecisioned` (`transactions.decisioned`) | ALLOW / REVIEW / HOLD + rule IDs | After decision | Tells the bank what to do; reporting | Decision | Core-banking adapter, lake, archive |
| `FraudAlertRaised` (`fraud.alerts`) | Alert with priority | On REVIEW or HOLD | Human follow-up | Decision | Alert Service, pager integration, archive |
| `AlertReviewed` (`alerts.reviewed`) | Analyst outcome (fraud / not fraud) | When an analyst resolves an alert | Closes the alert; ground-truth labels for retraining | Case Management | Alert Service, label store, archive |

Every consumer group has a matching dead-letter topic (`*.dlq`). A message that still fails after three retries with back-off is moved there with the error and stack trace in headers, so one bad message cannot block a partition.

*Event flow: every event type with its publisher and consumers.*

```mermaid
flowchart LR
  ING[Ingestion] -- TransactionReceived --> E1[(transactions.received)]
  E1 --> ENR[Feature Enrichment]
  E1 --> FL[Flink velocity aggregates]
  E1 --> ARC[S3 archive sink]
  ENR -- TransactionEnriched --> E2[(transactions.enriched)]
  E2 --> SCO[Fraud Scoring]
  SCO -- TransactionScored --> E3[(transactions.scored)]
  E3 --> DEC[Decision & Rules]
  E3 --> MON[Model monitoring<br/>drift / score distribution]
  DEC -- TransactionDecisioned --> E4[(transactions.decisioned)]
  E4 --> CORE[Core banking callback<br/>hold / release]
  E4 --> LAKE[Lake / reporting]
  DEC -- FraudAlertRaised --> E5[(fraud.alerts)]
  E5 --> ALR[Alert Service]
  E5 --> PAGE[Pager for critical alerts]
  CASE[Case Management] -- AlertReviewed --> E6[(alerts.reviewed)]
  E6 --> TRAIN[Label store / retraining]
  E6 --> ALR
  ANY[Any consumer:<br/>Enrichment, Scoring,<br/>Decision, Alert] -. poison message after 3 retries .-> DLQ[(*.dlq)]
  DLQ --> OPS[Ops triage + redrive]
```

## 5.2 Event envelope and example schemas

Events use Avro (or Protobuf) registered in a schema registry. All events share an envelope; fields are added only in backward-compatible ways.

```text
{
  "event_id": "01J9Z6...",              // UUIDv7, unique per event
  "event_type": "TransactionScored",
  "schema_version": 3,
  "occurred_at": "2026-12-18T19:02:11.482Z",
  "txn_id": "TXN-8f3c...",              // stable key across all events
  "account_id": "ACC-1029...",          // Kafka partition key
  "traceparent": "00-4bf92f...-00f067...-01",
  "payload": {
    "score": 0.97,
    "model_name": "card-fraud-gbm",
    "model_version": "12",
    "reason_codes": ["NEW_DEVICE", "VELOCITY_1H_HIGH", "MCC_RISK"],
    "latency_ms": 18
  }
}
```

| Event | Key payload fields |
|---|---|
| TransactionReceived | amount, currency, channel, merchant_id, MCC, card_token (never the PAN), device_id, geo, timestamp |
| TransactionEnriched | the above + feature vector and `feature_set_version` |
| TransactionDecisioned | action, threshold_set_version, matched_rule_ids, score |
| FraudAlertRaised | alert_id, priority (critical/high/medium), action, score, reason_codes |
| AlertReviewed | alert_id, analyst_id, outcome, notes_ref, reviewed_at |

**Partitioning and ordering.** All topics are keyed by `account_id`, so events for one account stay in order on one partition. Velocity features and de-duplication per customer depend on that order.

## 5.3 End-to-end transaction flow

*End-to-end flow of one transaction from the bank's systems to the analyst and back.*

```mermaid
sequenceDiagram
  autonumber
  participant C as Core banking
  participant G as API Gateway
  participant I as Ingestion Svc
  participant K as Kafka (MSK)
  participant E as Enrichment Svc
  participant R as Redis features
  participant S as Scoring Svc
  participant M as Model server
  participant D as Decision Svc
  participant A as Alert Svc
  participant B as Analyst BFF
  participant U as Analyst UI
  C->>G: POST /transactions (txn, Idempotency-Key)
  G->>I: forward (mTLS, traceparent)
  I->>I: validate schema, dedupe
  I->>K: TransactionReceived (acks=all)
  I-->>C: 202 Accepted (txn_id)
  K->>E: consume
  E->>R: get customer & velocity features
  E->>K: TransactionEnriched
  K->>S: consume
  S->>M: infer (gRPC, 50 ms timeout)
  M-->>S: score 0.97, model v12, top reasons
  S->>K: TransactionScored
  K->>D: consume
  D->>D: apply thresholds & rules
  D->>K: TransactionDecisioned (HOLD)
  K-->>C: decision consumed (hold card / payment)
  D->>K: FraudAlertRaised (high)
  K->>A: consume
  A->>A: persist alert (Aurora)
  A->>B: push alert
  B-->>U: WebSocket event (new alert)
  U->>B: GET /alerts/{id}
  B-->>U: alert details (cached)
  U->>B: POST /alerts/{id}/review (confirmed fraud)
  B->>K: AlertReviewed (via Case Svc)
```

## 5.4 Where the design deliberately is not event-driven

| Interaction | Style | Reason |
|---|---|---|
| Bank → Ingestion | Synchronous HTTPS/gRPC | Upstream systems need an immediate acknowledgement and idempotency guarantee. Ingestion returns `202` only after Kafka confirms the write (`acks=all`), so an acknowledged transaction is never lost. |
| Enrichment → Redis | Synchronous read | Sub-millisecond lookups; an extra event round trip would add latency for no benefit. |
| Scoring → Model server | Synchronous gRPC, 50 ms timeout | Inference is a pure function call; request/response keeps latency lowest and lets the model tier scale and canary independently. Timeout + fallback stops a slow model from stalling the stream. |
| UI ↔ BFF | REST queries + WebSocket push | Humans need interactive queries; pushes give real-time updates without polling. |

# 6. Frontend architecture

*Analyst frontend: SPA, Backend-for-Frontend, cache and push channel.*

```mermaid
flowchart LR
  UI[React SPA<br/>virtualised alert list] -- REST: paged queries --> BFF[Analyst BFF]
  BFF -- WebSocket: new/updated alerts --> UI
  BFF --> CACHE[(Redis<br/>alert summaries, 30s TTL)]
  BFF --> ALR[Alert Service]
  BFF --> CASE[Case Service]
  BFF --> CUST[Customer profile API]
  ALR -- alert events --> BFF
  CDN[CloudFront CDN<br/>static assets] --> UI
  IDP[Bank IdP - OIDC + MFA] --> BFF
```

- **Single-page app (React)** served from a CDN. The alert list is virtualised so thousands of rows stay smooth, and data is fetched with cursor-based pagination and server-side filters (priority, age, amount).
- **Backend-for-Frontend (BFF)** shapes data for the analyst screen. One call returns an alert with customer summary, recent transactions and case status, instead of the UI calling four services. The BFF is also where authentication (bank OIDC with MFA), authorisation (analyst role, region) and field masking happen, keeping that logic out of the core services.
- **Push, not poll.** The Alert Service pushes new and updated alerts to the BFF, which fans them out over WebSockets (sticky sessions or a Redis pub/sub backplane when the BFF has several replicas). Polling 200 analysts every second would generate load and still be slower.
- **Caching.** The BFF caches alert summaries and customer profiles in Redis for 30 s and invalidates on `AlertReviewed`. The UI uses stale-while-revalidate and optimistic updates when an analyst claims or closes an alert.
- **Performance budget.** First load under 2 s; alert detail under 200 ms (see SLOs).

# 7. Pattern breakdown: service mesh, BFF, caching, event-driven

| Pattern | Scalability | Resilience | Security | Observability |
|---|---|---|---|---|
| **Service mesh (Istio)** | Locality-aware load balancing; traffic splitting for canary models | Retries with budgets, timeouts, circuit breaking, outlier ejection | Automatic mTLS, workload identity, deny-by-default policies | Uniform L7 metrics and spans for every call, without code changes |
| **BFF** | Aggregation reduces chatty UI calls; scales with analyst count, separate from the hot path | UI degrades gracefully if a back-end service is slow (partial responses) | Single place for authN/Z and masking of card and personal data | One place to measure user-facing latency |
| **Caching (Redis)** | Removes repeated profile and feature reads; keeps feature lookups sub-ms at 1,000 TPS | Defaults used if cache is cold or down (degraded but working) | Only tokenised data cached; TTLs limit exposure | Hit-ratio and latency metrics |
| **Event-driven (Kafka)** | Partitions allow parallel consumers; buffers bursts | Consumers can fail and resume from offsets; DLQs isolate bad messages; replay | Topic-level ACLs, encryption in transit and at rest | Consumer lag is a direct backlog signal; events carry trace context |

# 8. Observability

*Telemetry pipeline: collection, storage, correlation and alerting.*

```mermaid
flowchart LR
  subgraph SVC[Each microservice pod]
    APP[App + OpenTelemetry SDK<br/>traces, metrics, JSON logs with trace_id]
    SC[Istio sidecar<br/>L7 metrics, spans]
  end
  APP -- OTLP --> COL[OTel Collector<br/>DaemonSet + gateway]
  SC -- OTLP/Prom --> COL
  LOG[Fluent Bit<br/>stdout logs] --> COL
  KX[Kafka exporter<br/>consumer lag] --> PROM
  COL -- traces --> TEMPO[(Tempo / X-Ray)]
  COL -- metrics + exemplars --> PROM[(Amazon Managed Prometheus)]
  COL -- logs --> LOKI[(OpenSearch / Loki)]
  PROM --> AM[Alertmanager] --> PD[PagerDuty / Slack]
  TEMPO & PROM & LOKI --> GRAF[Grafana dashboards<br/>SLO burn-rate panels]
```

## 8.1 How logs, metrics and traces are collected

- **Traces.** Every service uses the OpenTelemetry SDK. Ingestion starts the trace; the W3C `traceparent` travels in HTTP headers and in **Kafka message headers**, so a consumer continues the same trace. Spans are exported over OTLP to an OpenTelemetry Collector and stored in Tempo (or AWS X-Ray). Sampling is tail-based: keep 100% of errors, slow traces (> 300 ms) and all alerted transactions; 5% of the rest.
- **Metrics.** The SDK and Istio sidecars expose RED metrics (rate, errors, duration); a Kafka exporter exposes consumer lag; the model server exposes inference latency and score distributions. Prometheus (Amazon Managed Prometheus) stores them; Grafana shows dashboards.
- **Logs.** Structured JSON to stdout, collected by Fluent Bit into OpenSearch or Loki. Card numbers and personal data are never logged; only tokens and IDs.

## 8.2 Correlation

Every log line and span carries `trace_id`, `span_id`, `txn_id`, `account_id` (hashed) and `model_version`. Metrics carry **exemplars** (a sample `trace_id` attached to a latency histogram bucket). An engineer can therefore go from an SLO alert → the slow latency bucket → an example trace → the logs for that exact transaction in three clicks. Searching by `txn_id` returns every event, span and log line for one customer complaint or regulator query.

## 8.3 Key metrics

1. **End-to-end decision latency** (ingestion timestamp to `TransactionDecisioned`), p50/p95/p99. The regulatory requirement itself.
2. **Consumer lag per consumer group** (messages and seconds). The earliest sign of a stage falling behind, and the scaling signal.
3. **Throughput and error rate** per service (TPS, 5xx, DLQ messages per minute).
4. **Model health:** inference latency, fallback rate, score distribution and drift (population stability index), alert rate.
5. **Alert delivery latency** (scored to visible on the analyst dashboard).

## 8.4 Service level objectives (28-day rolling window)

| SLO | Metric used |
|---|---|
| 99% of transactions are decisioned within 300 ms of ingestion, and 99.9% within 1 s | `decision_latency_seconds` histogram |
| 99.95% of ingestion requests return a non-5xx response | Ingestion request counters |
| 99% of high and critical alerts are visible on the analyst dashboard within 2 s of scoring | `alert_delivery_latency_seconds` |
| Consumer lag on the hot path stays under 5 s for 99.5% of minutes | Kafka exporter lag (seconds) |
| 100% of `TransactionReceived` events are in the S3 archive within 15 minutes | Archive reconciliation job: Kafka offsets vs archived counts |
| 99% of BFF `GET /alerts` calls complete in under 200 ms | BFF request histogram |
| Model fallback (rules-only) used for fewer than 0.1% of transactions | Scoring fallback counter |

**Alerting** uses multi-window burn-rate rules (for example, page if 2% of the monthly error budget is spent in one hour; ticket if 5% in six hours), so on-call is paged for real customer impact, not noise. Lag, DLQ growth and drift have their own warning alerts.

# 9. Resilience

## 9.1 Single points of failure and mitigations

| Potential SPOF | Mitigation |
|---|---|
| Kafka cluster | MSK across 3 AZs, replication factor 3, `min.insync.replicas=2`, producers use `acks=all` and idempotence. Losing an AZ or a broker causes no data loss or downtime. Cross-region replication (MSK Replicator) to a warm-standby region. |
| Model server | At least 2 replicas per AZ behind the mesh; 50 ms timeout and circuit breaker; **rules-only fallback** score so transactions still get a decision (flagged `fallback=true` and re-scored by replay later). |
| Redis feature store | Cluster mode with replicas across AZs; on failure, enrichment uses conservative defaults and marks features as degraded. Velocity features can be rebuilt by Flink from Kafka. |
| Aurora (alerts and cases) | Multi-AZ with automatic failover; Aurora Global Database in the DR region; point-in-time recovery. |
| A single bad message (poison pill) | Bounded retries, then DLQ; partition keeps moving; DLQ redrive after fix. |
| A whole service deployment (bad release) | Canary releases via mesh traffic splitting, automatic rollback on SLO regression, at least 3 replicas spread across AZs with pod disruption budgets. |
| Region outage | Warm standby: replicated topics, Aurora global replica, infrastructure as code. Recovery target: RPO under 1 minute, RTO under 30 minutes. |
| API Gateway / ingress | Managed, multi-AZ; bank systems retry with the same idempotency key, so retries never double-count. |

*Disaster recovery and data protection.*

```mermaid
flowchart LR
  subgraph P[Primary region - 3 AZs]
    K1[(MSK: RF=3, min.insync=2)]
    S1[Services: 2+ replicas per AZ]
    A1[(Aurora Multi-AZ)]
  end
  subgraph D[DR region - warm standby]
    K2[(MSK replica)]
    S2[Services: scaled to minimum]
    A2[(Aurora Global DB replica)]
  end
  K1 -- MSK Replicator --> K2
  A1 -- storage replication --> A2
  K1 -- S3 sink --> S3[(S3 archive<br/>Object Lock, versioned,<br/>cross-region replicated)]
  S3 -. restore / replay .-> K1
  S3 -. restore / replay .-> K2
```

## 9.2 Data loss: prevention and restoration

- **At the edge:** a transaction is acknowledged only after Kafka has written it to at least two replicas. If Ingestion crashes before acknowledging, the caller retries with the same idempotency key.
- **Between stages:** consumers commit offsets only after their output event is written (at-least-once). Every consumer is idempotent on `event_id` / `txn_id`, so duplicates after a crash have no effect. Where exactly-once matters (Decision), Kafka transactions write output and offsets atomically.
- **Long-term:** Kafka Connect copies every topic to S3 with Object Lock (compliance mode, 7-year retention), versioning and cross-region replication. A reconciliation job compares offsets with archived counts and alerts on gaps.
- **Restoring:** the Replay Service reads any time range from S3 and republishes it to `replay.*` topics. Consumers process replay topics with the recorded model and threshold versions, so outcomes are reproducible for regulators, and gaps from an outage can be back-filled. Aurora is restored with point-in-time recovery; Redis is rebuilt from Kafka.

# 10. Scaling

Sizing: 1,000 TPS × about 2 KB per event ≈ 2 MB/s per topic, about 12 MB/s across all topics, which is modest for Kafka. The design targets **3,000 TPS** to leave headroom for spikes and replays.

| What | How it scales |
|---|---|
| **Individual microservices** | Stateless containers on EKS. **KEDA** scales each consumer on consumer lag (e.g. target lag < 500 messages), with CPU as a secondary signal; the BFF scales on connections and CPU. **Karpenter** adds and removes nodes. Floors of 2 to 3 replicas keep warm capacity off-peak; peak capacity is only paid for when used. Parallelism per consumer group is capped by partition count, so topics start with **24 partitions** (one consumer handles roughly 150 TPS, giving room to about 3,600 TPS). |
| **Model inference** | Separate autoscaling for the model server on request rate and latency; batching small requests on CPU or GPU; canaries of new model versions at 5% traffic. |
| **Event messaging** | Add MSK brokers and rebalance partitions; tiered storage keeps disk costs flat as retention grows. Partition counts are planned up front because increasing them later changes key-to-partition mapping. |
| **Analytic workloads** | Kept off the hot path entirely. Flink scales by job parallelism; reporting and audits query the S3/Iceberg lake with Athena or Redshift Serverless, which scale per query; retraining runs on on-demand SageMaker jobs. An auditor's heavy query never competes with live scoring. |

# 11. Technology stack and justification

| Layer | Choice | Why | Alternatives considered |
|---|---|---|---|
| Event backbone | Apache Kafka on Amazon MSK | Durable, ordered, partitioned log; high throughput; replay by offset; mature ecosystem (Connect, Schema Registry, Flink) | Kinesis (simpler, but shard limits and shorter native retention); RabbitMQ (no log-based replay) |
| Compute | Kubernetes (EKS) + KEDA + Karpenter | Portable, mature autoscaling on custom metrics like lag; mesh support | Lambda: cold starts and per-invocation cost at sustained 1,000 TPS; ECS: fine, but weaker ecosystem for KEDA and Istio |
| Service mesh | Istio | mTLS, traffic splitting, resilience policies, telemetry | Linkerd (lighter, fewer traffic-management features) |
| Services | Java/Kotlin (Spring Boot, Kafka Streams) for hot path; Python for ML tooling | Mature Kafka clients, low GC-tuned latency, bank skill base | Go (excellent but fewer in-house skills) |
| Stream processing | Apache Flink (Amazon Managed Service for Apache Flink) | Stateful windowed aggregations with exactly-once state | Kafka Streams (good for per-service logic, used inside services) |
| Online features | Redis Cluster (ElastiCache), optionally via Feast | Sub-ms reads; shared online/offline feature definitions avoid training-serving skew | DynamoDB (single-digit ms, higher latency) |
| Model serving | KServe or Triton on EKS (or SageMaker endpoints) | Versioned models, canary, autoscaling, GPU/CPU | Embedding the model in the service (couples releases) |
| ML lifecycle | SageMaker Pipelines + model registry | Reproducible retraining, approvals, lineage for model risk governance | MLflow + Kubeflow |
| Operational DB | Aurora PostgreSQL | Relational alerts/cases, transactions, Multi-AZ and Global DB | DynamoDB (harder ad-hoc analyst queries) |
| Archive / lake | S3 with Object Lock + Apache Iceberg; Athena/Redshift Serverless | Immutable (WORM) retention, cheap, queryable, time travel | HDFS (operational burden) |
| Observability | OpenTelemetry, Prometheus, Tempo, Loki/OpenSearch, Grafana, Alertmanager → PagerDuty | Open standards, vendor-neutral, correlation via exemplars | Datadog / New Relic (faster to adopt, higher cost and lock-in) |
| Frontend | React SPA, CloudFront, BFF in Node.js/TypeScript | Fast UI iteration; BFF in the same language as the UI team | Server-rendered pages (less interactive) |
| Security | API Gateway, OIDC with MFA, KMS encryption, tokenisation of card data, Secrets Manager | Meets PCI DSS-style controls; card numbers never enter the pipeline | – |

# 12. Critical evaluation: trade-offs and risks

**Eventual consistency vs latency.** Splitting into stages joined by Kafka adds a few milliseconds per hop and means the decision is asynchronous. In exchange, each stage scales and fails independently, and every intermediate result is recorded. For a bank, the audit trail and isolation are worth more than the 10 to 20 ms saved by a monolith; the latency budget (300 ms) still holds.

**At-least-once delivery.** Exactly-once across all services is expensive and fragile. The design accepts at-least-once delivery and makes consumers idempotent, using Kafka transactions only in the Decision stage where a duplicate action would matter. The risk is a bug in idempotency logic; mitigated with contract tests and duplicate-injection tests.

**Fail-open vs fail-closed.** If the model is down, should transactions be allowed or held? Holding everything would stop the bank's payments; allowing everything would open a fraud window. The rules-only fallback is a middle path: it keeps decisions flowing with a conservative rule set, flags them, and re-scores them via replay when the model returns. The thresholds for this are a business and risk decision, documented and approved by the fraud and risk teams.

**Microservice complexity.** Seven services, a mesh and a streaming platform need platform engineering skills, good automation and strong observability. The bank has already moved its other services to cloud native, so this reuses existing platform capability rather than creating it. Services are kept coarse (seven, not twenty) to limit the overhead.

**Synchronous model call.** It introduces a dependency on the hot path, but it keeps latency low and makes models independently deployable. Timeouts, circuit breaking and fallback contain the risk.

**Cost.** Kafka with 3x replication, a 7-year immutable archive and full observability are not cheap. Elastic scaling of compute, tiered Kafka storage, S3 lifecycle tiers (Glacier for older archive data) and trace sampling keep the steady-state cost close to average load rather than peak. The cost of a regulatory breach or undetected fraud is far higher.

**Model risk and fairness.** An ML model that blocks payments must be explainable and governed. Every score records model version and reason codes; models pass through a registry with validation and approval steps, consistent with model risk management expectations such as OSFI Guideline E-23 in Canada or SR 11-7 in the US. Analyst feedback closes the loop, and drift monitoring triggers review. Feature choices are reviewed so that protected characteristics are not used directly or by proxy.

**Data privacy.** The pipeline handles tokenised card references only; personal data is masked in the BFF and excluded from logs. Retention in the archive follows regulatory minimums, and access to replay is restricted and audited.

**Vendor lock-in.** Managed AWS services speed delivery. Open interfaces (Kafka, Kubernetes, OpenTelemetry, Iceberg) keep the option of moving or running hybrid.

# 13. Deployment in practice

- **Cloud:** AWS in a primary Canadian region with a warm standby in a second region (for data-residency needs), deployed with Terraform and GitOps (Argo CD).
- **AWS-specific adaptations:** MSK partition counts and broker sizes are fixed per cluster, so capacity is planned ahead and tested; MSK has a maximum partitions-per-broker guideline that bounds topic design. EKS pods consuming Kafka need IAM roles for service accounts to authenticate with MSK IAM. Istio on EKS needs careful node sizing for sidecars (or Istio ambient mode to reduce overhead). Aurora Global Database promotes the DR replica in about a minute, which fits the RTO.
- **Delivery:** blue/green for the BFF, canaries for services and models with automated SLO-based rollback; contract tests on event schemas in CI; chaos experiments (broker loss, AZ loss, model timeout) each quarter.

# 14. Preparing for unusual load (audits, year-end)

- **Pre-scaling on a calendar.** Known peaks (paydays, Black Friday, year-end, scheduled audits) get scheduled scaling: raised replica floors, pre-provisioned nodes and model replicas the day before, so autoscaling is not racing the spike.
- **Isolate audit and reporting load.** Auditors query the S3/Iceberg lake and Redshift Serverless, never Kafka or Aurora on the hot path. Large replays run on separate `replay.*` topics and consumer groups with lower priority and rate limits.
- **Load test above peak.** Run regular load tests at 3x peak with production-like data (replayed, anonymised) to validate lag recovery and SLOs.
- **Back-pressure and prioritisation.** If lag grows, Kafka buffers safely; KEDA adds consumers; non-critical consumers (lake, monitoring) are throttled first. Alert priorities ensure analysts see critical alerts first.
- **Capacity reviews.** Quarterly reviews of partition counts, broker utilisation and cost against forecast transaction growth.

# 15. Conclusion

The proposed platform turns a slow batch process into a real-time, event-driven system that meets the new regulatory requirements: every transaction is scored within milliseconds, analysts see high-confidence fraud within seconds, every input and decision is immutably recorded and replayable, and the system scales with demand rather than being sized for peak. Its main costs are operational complexity and infrastructure spend, which are contained through managed services, coarse service boundaries, elastic scaling and strong observability. The trade-offs favour auditability, resilience and safety, which are the right priorities for a financial institution.
