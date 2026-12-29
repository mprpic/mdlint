# Reports

- Send to a named endpoint:
  ```http
  Reporting-Endpoints: main="https://example.com"
  ```
- Send to the default endpoint:
  ```http
  Reporting-Endpoints: default="https://example.com"
  ```

Then start the server:
```bash
server --start
```
It listens on port 80.
