# NewsGuard release review

**Release status — staging candidate only.** No live release, DNS, credentials or hosting changes. Based on 07c1633. Use the existing local launcher for development. Keep the development service on loopback.

## What was tested

85 Python tests passed on Windows with Python 3.13, including seven new production configuration tests. The Node browser-control fixture, JavaScript syntax checks and installed Python dependency consistency check passed. The latter checks compatibility only. No live credentials were needed.

The offline burst exercise used one Flask process, 64 client threads and synthetic ten-story feeds. 2,000 of 2,000 homepage requests completed. With 100 ms simulated search latency, 9 of 2,000 searches completed during that run and 1,991 received HTTP 429. A subsequent search succeeded. Counts vary by machine and scheduling. This tests refusal and recovery, not simultaneous internet capacity. No load was sent to publishers or external APIs.

## Configuration for a future staging environment

1. Use a dedicated Linux host with systemd, Python 3.13, Nginx and a service account named newsguard. The example assumes the proxy group is www-data. Install only application code, templates, static assets and runtime requirements in /opt/newsguard. Keep it read-only for the service account. No repository metadata, training data, local environment, development caches or saved models belong in the web root.
2. Build an isolated venv at /opt/newsguard/venv from requirements-production.txt. Resolve and audit the exact Linux environment, retain the resolved versions and hashes for the release and reuse that environment. Exclude optional ML packages unless independently reviewed. Run the new security workflow on an isolated Linux runner before promotion. The supplied workflow never deploys.
3. Use a root-owned mode 0600 /etc/newsguard.env outside the project. Set NEWSGUARD_PRODUCTION=1, NEWSGUARD_HOST to the actual lowercase DNS hostname, NEWSGUARD_DISK_CACHE=0 and NEWSGUARD_SECRET to an independently generated 64-character hex value from Python secrets.token_hex(32). Keep it identical across workers. Rotation invalidates sessions. Supply GNEWS_API_KEY for headlines and optionally TAVILY_API_KEY and NEWSGUARD_GEMINI_KEY. Set provider-side spending caps and disable paid overages. Do not send sensitive test data. Leave NEWSGUARD_RSS unset unless trusted feeds are approved.
4. Review deploy/newsguard.service for the target. Use the Unix socket exclusively. The proxy must overwrite incoming forwarding headers. Expose only the proxy and restrict service egress to required public web traffic and trusted DNS. Deny cloud metadata, private destinations and management networks at the network layer. Keep administration private.
5. Set the actual hostname and certificate paths everywhere in deploy/nginx.conf. Install it inside the Nginx http context. Create its cache directory with proxy-only write access. Use a valid certificate and test renewal. Validate nginx -t and systemd-analyze verify. Set worker_connections and process file limits for measured traffic, allowing for upstream sockets. HSTS lasts one year. Confirm HTTPS works permanently before enabling it on the real domain.
6. Run the isolated proxy test in deploy/ci-edge.sh on a disposable Linux runner. It substitutes loopback listeners and a temporary certificate. It requests 1,000 concurrent public pages with no provider keys. This test was authored but could not run on the Windows workspace. Test search, article preview, OCR, PDF, dictation, video, extension, CSP, private response isolation and expiry in real browsers over staging HTTPS. Recheck with the final domain, proxy and certificate.
7. Require a clean vulnerability scan of Python, browser dependencies and the host image. Review external JavaScript, workers, language files and model downloads. Prefer reviewed self-hosted assets for sensitive deployments. Confirm CSP compatibility after changes. Verify provider processing terms and the displayed privacy notice for your audience.
8. Before public release run a staged, authorised traffic test with synthetic upstreams, then a small provider-approved test. Track successful requests, 429s, timeouts, p95 latency, memory, active connections, cache hits and provider costs separately. Avoid logging queries, URLs, credentials, cookies or request bodies. Test rollback with the last known-good application and proxy configuration. Drain and restart workers to discard in-memory state.

## Capacity and privacy decisions

The example uses one Nginx gateway and four Gunicorn workers with eight threads each. Shared limits cover only this gateway. Requests for public feeds can reuse the same cached response for 60 seconds. Each process also coalesces category refreshes. Static assets use a separate cache key. Private pages are never proxy cached. The cookie carries a random checker verification token and session metadata only. The form submits it automatically. API clients need the same session cookie, exact Origin and X-CSRF-Token from GET /detect. The cookie expires in 30 minutes. Search and preview forms require same-origin POST. The production app is anonymous. CSRF protection does not identify users or prevent scripted traffic.

The starting policy is 10 expensive submissions per minute per IP and 60 across the gateway, with small bursts. The busy routes also allow 24 active connections across the gateway and four per IP. Each process can handle three ordinary submissions plus three streamed checks concurrently. A timed-out stream may continue consuming a bounded worker until its provider calls end. Extra requests get a retry response. Users sharing an IP can hit the limit together. This policy favours availability and low costs. Thousands of completed checks at once require funded provider capacity, a bounded background queue with private per-job access, more workers and a measured service target. Multiple gateways need coordinated quotas. If adding a CDN, configure trusted client addressing and share only the public homepage categories and approved static assets.

## Coverage of the supplied 30 controls

| Guide items | Review and remaining work |
|---|---|
| 1, 2, 8, 9, 15, 17, 18, 22, 23, 29 | Anonymous public service without accounts, roles, JWT, private object records, OAuth or reset links. Static asset allowlist, explicit API fields, signed session and random verification token. Retest if accounts are added. |
| 3, 13 | Credentials stay on the server. The earlier targeted history scan found no current keys. Broader secret scanning and deployment secret review remain release checks. GitHub remains public. |
| 4–7 | No pricing, checkout, order or reward features. |
| 10 | Model has no tools, receives untrusted text instructions and returns structured citations. Validate answer quality independently. Prompt manipulation remains possible. |
| 11, 24, 27 | Jinja escaping, fixed templates, restricted links, no dynamic template compilation, CSP, frame denial and no client-side merging of untrusted options identified. Browser and CDN verification pending. |
| 12, 14 | Client-side media processing, server rejects form files, parameterised SQLite cache disabled in production. Browser decoders and external libraries still need updates. |
| 16, 25 | Bounded inputs, worker admission, timeouts, proxy limits and offline recovery test. Regex worst-case performance and production saturation remain unverified. |
| 19, 20, 21 | Same-origin submissions, no permissive CORS, checker tokens, public-IP validation on each article redirect and standard ports. Confirm network restrictions on the host. |
| 26 | Uses HTTP response streaming. No WebSockets. |
| 28, 30 | Automated audit and Linux deployment templates added. Dependency advisory scans, TLS, Nginx, Gunicorn and real server load tests still pending. |
