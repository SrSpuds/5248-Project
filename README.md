# Shor's algorithm on IBM Quantum → breaking a toy RSA vault

This project locks a program behind a toy RSA public key `(N, e)` and unlocks it by
factoring `N = 15` with Shor's algorithm on real IBM quantum hardware.

```
IBM Quantum     --(counts)--> Program #1        --(factors.json)--> rsa_toy.py    --(d)--> secret --> hidden program runs
(ibm_marrakesh)               (shor_decoder.py)                     (Program #4)
```

---

## Stage 1: Account and environment setup

On the IBM Quantum Platform:

1. Created a free IBMid account
2. Copied the api key from the dashboard and the instance CRN from the Instances page.
3. Available devices on this plan: `ibm_marrakesh`, `ibm_kingston`, `ibm_fez` (156 qubits each).

Locally:

1. Installed `qiskit` 2.6.3, `qiskit-ibm-runtime` 0.52.1, `qiskit-aer` 0.18.4 (local
   simulator) and `truststore` 0.10.5.
2. Saved the credentials once with
   `QiskitRuntimeService.save_account(token=..., instance=..., set_as_default=True)`.
   They are stored in `~/.qiskit/qiskit-ibm.json`, outside this folder.

## Stage 2: Build the order-finding circuit

Locally: `quantum/shor_circuit.py`, adapted from IBM's Shor's algorithm tutorial
(https://quantum.cloud.ibm.com/docs/en/tutorials/shors-algorithm).

| Piece                                | What it does 
| ---                                  |---
| Counting register `C` (8 qubits)     | Hadamards, then phase estimation; outcomes `y` run 0–255, phase = `y/256` 
| Target register `T` (4 qubits)       | Starts in `|1⟩`; holds `a^x mod 15` 
| Controlled multiply-by-`a^(2^k)`     | One per counting qubit. Multiplying by 2 mod 15 is a cyclic bit shift (16 ≡ 1), so the gates are just SWAPs; multiplying by 14 ≡ −1 flips all 4 bits. Powers equal to 1 are skipped 
| Inverse QFT, then measure into `out` | Turns the phase into a readable integer `y` 

- For `a = 2`, the powers `a^(2^k) mod 15` are `[2, 4, 1, 1, 1, 1, 1, 1]`, so only
  controlled `M_2` and `M_4` are needed. For `a = 4` only `M_4` is needed.
- Each multiply gate is simulated on every `x` coprime to 15 and checked against `b·x mod 15`.
- Supports `a = 2, 4, 7, 8, 11, 13, 14`.

```powershell
python -m quantum.shor_circuit --a 2 --draw --backend ibm_marrakesh
```

Output: `figures/circuit_a2.png`. The logical circuit is 12 qubits and only 5 layers deep,
but compiled for `ibm_marrakesh` it becomes about 250 two-qubit gates (depth ~570).
That depth is why hardware results are noisy.

## Stage 3: Simulator runs

Locally: free, unlimited, no queue. `quantum/run_shor.py sim`.

```powershell
python -m quantum.run_shor sim --a 2                          # ideal (noise-free)
python -m quantum.run_shor sim --a 2 --noisy ibm_marrakesh    # IBM's noise model of that device
```

The `--noisy` run downloads `ibm_marrakesh`'s calibration data from the platform to
build a noise model, but runs entirely on this computer.

| Run                | Shots on expected peaks                        | Distinct outcomes 
| ---                | ---                                            | ---
| a = 2, ideal       | 1024/1024 (100%), peaks at y = 0, 64, 128, 192 | 4 
| a = 2, noisy model | 643/1024 (62.8%)                               | 98 
| a = 4, ideal       | 1024/1024 (100%), peaks at y = 0, 128          | 2 
| a = 4, noisy model | 613/1024 (59.9%)                               | 75 

## Stage 4: Hardware runs 

On the IBM Quantum Platform:

1. Each circuit was compiled for `ibm_marrakesh` and submitted with
   `SamplerV2` in job mode, 1,024 shots. It used the tutorial's error-suppression
   options: dynamical decoupling (`XpXm`) and gate twirling.
2. The jobs waited in IBM's queue, ran on the chip, and IBM stored the results under
   each job ID. The jobs and their histograms are also visible on the platform's
   Workloads page.

Locally:

```powershell
python -m quantum.run_shor hardware --a 2 --backend ibm_marrakesh   # submit, log job ID
python -m quantum.run_shor status                                   # queued / running / done
python -m quantum.run_shor retrieve <JOB_ID>                        # download and save counts
```

Job IDs are written to `results/jobs.json` the moment they are submitted, so results
can be fetched later even if the window is closed.

| Run   | Job ID                 | Date       | QPU time | 2-qubit gates | Shots on expected peaks 
| ---   | ---                    | ---        | ---      | ---           | ---
| a = 2 | `dca867saia7s73eqv7o0` | 2026-12-05 | 3 s      | 251           | 248/1024 (24.2%) 
| a = 4 | `dca869i47qes73bkm900` | 2026-12-05 | 3 s      | 162           | 266/1024 (26.0%) 

Expected peaks are still the tallest bars, but most shots are spread across ~180–190 
other outcomes. For `a = 4`, outcomes 64 and 192 appear, which are impossible without noise.

Saved per run (record list): `results/<run>.json` (date, backend, job ID,
shots, a, full counts, QPU seconds) and `figures/<run>.png` (histogram).

## Stage 5: Program #1, the decoder 

Locally: `shor_decoder.py`. No platform access is needed; it reads the saved counts.

For every measured outcome `y`:

1. Phase: `φ = y / 256`, kept as an exact fraction.
2. Candidate order: `r` = denominator of `Fraction(φ).limit_denominator(15)` (continued fractions).
3. Validate: `pow(a, r, 15) == 1`?
4. Factor: if `r` is even and `a^(r/2) ≢ −1`, compute `gcd(a^(r/2) ± 1, 15)`.
   Success if a factor lies strictly between 1 and 15.

```powershell
python shor_decoder.py            # all runs in results/
python shor_decoder.py --table    # every outcome, not just the top ones
```

Success rate (shots leading to a correct factorization / total shots):

| a | Ideal sim | Noisy sim | Hardware | Ideal (theory) 
|---| ---       | ---       | ---      | ---
| 2 | 48.2%     | 32.3%     | 18.5%    | 50% 
| 4 | 47.0%     | 34.6%     | 27.0%    | 50% 

- Outcomes next to a peak still work. For example, y = 66 rounds to 1/4, giving r = 4.
- For `a = 2`, y = 128 gives r = 2, which fails validation (2² = 4 ≢ 1). That's why the ideal rate is 50%, not 75%.


Outputs:

- `results/decoded/<run>.csv`: per-outcome table, y | shots | phase | r | valid | factors.
- `results/success_rates.csv`: one row per run, simulator and hardware side by side.
- `figures/compare_a2.png`, `figures/compare_a4.png`: stacked histograms, with outcomes that gave factors in blue.
- `results/factors.json`: hardware attempts only, each tagged with its job ID, so
  the key is traceable to a real quantum run.

Both hardware runs found 15 = 3 × 5.

## Stage 6: Program #4, breaking the toy RSA key

Locally: `rsa_lock/` package.

```powershell
python -m rsa_lock lock payloads/hello --N 15 --e 3 -o vaults/hello_n15.vault.json
python -m rsa_lock unlock vaults/hello_n15.vault.json --factors results/factors.json
```

The unlock printout:

```
Public key        N = 15, e = 3
Factors           N = 3 x 5   [from results\factors.json (outcome y = 128)]
phi(N)            (3-1)(5-1) = 8
Private key       d = 3   (check: e*d mod phi = 1)
Ciphertexts       [6, 12, 4, 2, 12, 13, 6, 7, 4, 1, 1, 8, 12, 10, 14, 14]
Decrypted secret  [6, 3, 4, 8, 3, 7, 6, 13, 4, 1, 1, 2, 3, 10, 14, 14]
Key check         OK, vault unlocked: main.py, secret_message.py
--- running main.py ---
Hello, Math 5248! This program was locked behind RSA (N = 15) and unlocked with factors from a quantum computer.
```

The factors came from outcome y = 128 of the `a = 4` hardware job (`dca869i47qes73bkm900`),
the most-measured outcome that gave a factorization. Then:

1. `φ = (p−1)(q−1) = 8`.
2. `d = 3⁻¹ mod 8 = 3`, by the extended Euclidean algorithm.
3. Each `c_i` is decrypted with `c^d mod 15`.
4. The recovered secret passes the key check, and the hidden program runs.

---

## Reproduce everything

```powershell
python -m unittest discover -s tests -v                         # RSA math, decoder, vault (20 tests)
python -m quantum.shor_circuit --a 2 --draw                     # build and check the circuit
python -m quantum.run_shor sim --a 2                            # stage 3
python -m quantum.run_shor sim --a 2 --noisy ibm_marrakesh
python -m quantum.run_shor hardware --a 2 --backend ibm_marrakesh   # stage 4 (uses QPU time)
python -m quantum.run_shor retrieve <JOB_ID>
python shor_decoder.py                                          # stage 5
python -m rsa_lock unlock vaults/hello_n15.vault.json --factors results/factors.json   # stage 6
```

## Project layout

| File                      | What it does 
| ---                       | ---
| `quantum/ibm_connect.py`  | Connects to IBM Quantum
| `quantum/shor_circuit.py` | Builds and checks the Shor circuit for N = 15 
| `quantum/run_shor.py`     | Simulator runs, hardware submit/status/retrieve, saves results and histograms 
| `shor_decoder.py`         | Program #1: counts -> phase -> r -> factors, success rates, `factors.json` 
| `rsa_lock/rsa_toy.py`     | Program #4 math: `rsa_encrypt`, `compute_phi`, `private_exponent` (extended Euclidean algorithm), `rsa_decrypt`, with modular exponentiation done by square-and-multiply |
| `rsa_lock/factors.py`     | Reads and checks the factors of `N` from Program #1's `factors.json` 
| `rsa_lock/vault.py`       | Packs the payload, does the symmetric encryption and key check, and extracts, runs or imports the unlocked program 
| `rsa_lock/__main__.py`    | Command line (`lock`, `inspect`, `unlock`) 
| `payloads/hello/`         | Sample two-file program to lock 
| `results/`                | Raw counts per run, `jobs.json`, decoded tables, `success_rates.csv`, `factors.json` 
| `figures/`                | Circuit diagram, per-run histograms, simulator-vs-hardware comparisons 
| `vaults/`                 | `hello_n15.vault.json` (N = 15, e = 3) and `hello.vault.json` (N = 21, e = 5) 
| `tests/`                  | Checks the RSA math and decoder against the design doc values, plus end-to-end vault and cli tests 

## Toy-RSA vault reference

```powershell
# Lock anything: a .py file, a folder (runs main.py), or any file
python -m rsa_lock lock payloads/hello                  # N=15, e=3 by default
python -m rsa_lock lock my_folder --entry app.py
python -m rsa_lock lock payloads/hello --N 21 --e 5     # simulator-only N

# See what an attacker sees
python -m rsa_lock inspect vaults/hello_n15.vault.json

# Break it with Program #1's output and run the hidden program
python -m rsa_lock unlock vaults/hello_n15.vault.json --factors results/factors.json
python -m rsa_lock unlock vaults/hello_n15.vault.json --factors results/factors.json --extract unlocked/hello -- arg1 arg2
python -m rsa_lock unlock vaults/hello_n15.vault.json --p 3 --q 5     # manual, testing only
```

Wrong factors (or a wrong `d`) give the wrong secret, so the key check fails and
the vault stays `LOCKED`.

### factors.json (Program #1's output)

Any one of these shapes is accepted:

```json
{"N": 15, "p": 3, "q": 5}
{"N": 15, "factors": [3, 5]}
{"N": 15, "attempts": [{"y": 0, "shots": 250, "factors": null},
                       {"y": 64, "shots": 260, "factors": [3, 5]}]}
```

With `attempts`, the first row with a valid factorization is used, and the unlock
printout names which outcome `y` it came from.

### Using unlocked code from Python

```python
from rsa_lock import open_vault

payload, trace = open_vault("vaults/hello_n15.vault.json", "results/factors.json")
print(trace.phi, trace.d, trace.recovered)   # every intermediate value, for slides

mod = payload.import_module()   # import the entry file and call its functions
print(mod.greet("Math 5248"))

payload.run(["arg1"])           # or run it as a program
payload.extract("unlocked/hello")
payload.read("data.txt")        # or read a file's bytes without touching disk
```

### How the lock works

1. 16 random numbers `s_i` in `[0, N)` form the secret.
2. Each is RSA-encrypted, `c_i = s_i^e mod N`. Only the `c_i` are stored.
3. `SHA-256/PBKDF2(s_1..s_16)` is the key that encrypts the zipped payload
   (SHAKE-256 keystream), with an HMAC to detect a wrong key or tampering.
