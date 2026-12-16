# Sample DR plan (sanitized excerpt)

| Service / datastore | Tier | Standby |
|---|---|---|
| Cosmos DB (catalog) | 1 | Second region, running, auto-failover enabled |
| SQL `orders` | 1 | Failover group secondary, running |
| Web BFF (App Service) | 1 | Running small plan in secondary |
| AKS orders API | 1 | Running 1 node in secondary |
| Front Door + WAF | 1 | Second origin, 30 s probes |
| PostgreSQL + profile ACA | 2 | GP cross-region replica running |
| Service Bus | 2 | Not replicated; recreated at failover |
| Foundry / support | 3 | IaC redeploy |
