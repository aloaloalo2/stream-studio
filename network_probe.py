"""Bounded, approximate VPS-to-Cloudflare throughput probe. No browser metrics."""
import http.client
import secrets
import time


PROBE_INTERVAL = 24 * 3600
PROBE_MAX_AGE = 48 * 3600
PROBE_SIZES = (100_000, 1_000_000, 10_000_000, 25_000_000)
PROBE_MAX_BYTES = 2 * sum(PROBE_SIZES)


class ProbeCancelled(Exception):
    pass


def measure_network(cancelled, connection_factory=http.client.HTTPSConnection, clock=time.monotonic, pause=time.sleep):
    """At most 72.2 MB payload, 20 s deadline + current socket timeout (4 s).

    These are conservative single-connection path estimates, not a physical port
    limit or a guarantee about the separate route to YouTube. The warmup is
    excluded; larger samples reduce the influence of connection setup and RTT.
    """
    deadline = clock() + 20
    connection = connection_factory('speed.cloudflare.com', timeout=4)
    transferred = 0
    block = b'\0' * 65536
    results = {}
    last_request = None

    def rejected_sample(response, measured):
        # Keep a valid smaller sample when this endpoint refuses a larger size.
        # Do not retry a rejection, change endpoints, or treat service outages as
        # successful measurements. Reset the connection for the other direction.
        return response.status in (403, 413) and measured is not None

    def check():
        if cancelled():
            raise ProbeCancelled()
        if clock() >= deadline:
            raise TimeoutError('Network probe deadline reached')

    try:
        for direction in ('rx', 'tx'):
            measured = None
            for size in PROBE_SIZES:
                check()
                # A fast VPS must not burst the public endpoint with many tiny
                # requests. Pacing is outside the timed payload measurement.
                while last_request is not None and clock()-last_request < 0.25:
                    check()
                    pause(min(0.05,0.25-(clock()-last_request)))
                last_request=clock()
                headers = {'User-Agent': 'MultiBot-Stream/1.3', 'Accept-Encoding': 'identity',
                           'Cache-Control': 'no-store'}
                nonce = secrets.token_hex(8)
                if direction == 'rx':
                    connection.request('GET', f'/__down?bytes={size}&probe={nonce}', headers=headers)
                    response = connection.getresponse()
                    if response.status != 200:
                        if rejected_sample(response, measured):
                            connection.close()
                            connection = connection_factory('speed.cloudflare.com', timeout=4)
                            break
                        raise ValueError(f'Download measurement HTTP {response.status} ({size} bytes)')
                    # Time payload reads; connection setup and headers are warmup.
                    started = clock()
                    received = 0
                    while received < size:
                        check()
                        chunk = response.read(min(65536, size - received))
                        if not chunk:
                            raise ValueError('Incomplete speed measurement response')
                        received += len(chunk)
                        transferred += len(chunk)
                    # Finish this bounded response so the TLS connection is reusable.
                    if response.read(1):
                        raise ValueError('Unexpected speed measurement response size')
                else:
                    connection.putrequest('POST', f'/__up?probe={nonce}', skip_accept_encoding=True)
                    for name, value in headers.items():
                        connection.putheader(name, value)
                    connection.putheader('Content-Type', 'application/octet-stream')
                    connection.putheader('Content-Length', str(size))
                    connection.endheaders()
                    started = clock()
                    sent = 0
                    while sent < size:
                        check()
                        chunk = block[:min(len(block), size - sent)]
                        connection.send(chunk)
                        sent += len(chunk)
                        transferred += len(chunk)
                    response = connection.getresponse()
                    if not 200 <= response.status < 300:
                        if rejected_sample(response, measured):
                            connection.close()
                            connection = connection_factory('speed.cloudflare.com', timeout=4)
                            break
                        raise ValueError(f'Upload measurement HTTP {response.status} ({size} bytes)')
                    if len(response.read(65537)) > 65536:
                        raise ValueError('Unexpected speed measurement response')
                elapsed = clock() - started
                if size != PROBE_SIZES[0] and elapsed >= 0.02:
                    measured = size * 8 / elapsed / 1e6
                if size != PROBE_SIZES[0] and elapsed >= 0.6:
                    break
            if measured is None or not 0 < measured <= 100000:
                raise ValueError('Speed measurement was inconclusive')
            results[direction + '_mbps'] = measured
        check()
        return {**results, 'source': 'Cloudflare', 'payload_bytes': transferred,
                'approximate': True}
    finally:
        connection.close()
