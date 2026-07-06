# Dependency Allowlist

This file mirrors `C:\Users\84475\Documents\耿同学agent\geng_agent\security.py`.

Allowed requirement names:

- `numpy`
- `scipy`
- `matplotlib`
- `scikit-learn`
- `sklearn`
- `reedsolo`
- `pillow`
- `pandas`
- `sympy`
- `numba`
- `torch`
- `scikit-commpy`
- `galois`
- `networkx`
- `h5py`
- `tqdm`

Requirement-to-import mappings:

| Requirement | Import roots |
| --- | --- |
| `scikit-learn` | `sklearn` |
| `sklearn` | `sklearn` |
| `pillow` | `PIL` |
| `scikit-commpy` | `commpy` |
| `matplotlib` | `matplotlib`, `mpl_toolkits` |

Rules:

- Standard library and local project modules do not go into `requirements.txt`.
- Third-party imports must map to an allowed requirement.
- `requirements.txt` must contain plain package names only: no versions, URLs, VCS refs, local paths, flags, or explanatory text.
- Do not silently hide third-party import failures with broad `try/except`.
- Prefer installed, mature libraries for standard communication primitives when they match the paper's method; do not replace a custom paper algorithm with a convenient library primitive.
- Do not add adjacent packages unless the agent project whitelist changes first.
