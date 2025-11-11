from fastapi.testclient import TestClient
import main

def run():
    client = TestClient(main.app)
    print('REQUEST: GET /healthz')
    resp = client.get('/healthz')
    print('status:', resp.status_code)
    print('body:', resp.json())

    print('\nREQUEST: GET /resumo (no auth)')
    resp2 = client.get('/resumo')
    print('status:', resp2.status_code)
    print('headers:', dict(resp2.headers))
    print('body:', resp2.text)

if __name__ == "__main__":
    run()
