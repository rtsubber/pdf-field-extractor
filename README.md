# pdf-field-extractor

Turn a PDF into validated, typed fields using a local LLM — with no string
parsing, no regex rescue, and no data leaving the machine.

The idea is small and specific: **don't ask a model for JSON and then hunt for
the braces.** Declare a [Pydantic](https://docs.pydantic.dev) schema, hand it to
the model, and let the decoder produce something that is correct by
construction. When the model can't fill a field it returns `null` instead of
inventing one; when it returns garbage, you get a loud validation error instead
of a silently wrong record.

```
$ python extractor.py statement.pdf
source:  statement.pdf
model:   qwen3.5:9b
  document_type            credit card statement
  issuer                   EXAMPLE BANK, N.A.
  account_last4            0000
  statement_date           2026-03-14
  due_date                 2026-04-09
  period                   Feb 15 - Mar 13, 2026
  balance                  1234.56
  minimum_payment          35
  amount_due_this_period   1234.56
  apr                      19.24
  credit_limit             4500
```

`balance` is a `Decimal`, `statement_date` is a real `date`, and
`document_type` is constrained to a fixed vocabulary. Nothing downstream has to
re-check any of that.

## Why this shape

The script this replaced worked like this:

```python
start, end = reply.find("{"), reply.rfind("}")
return json.loads(reply[start:end + 1])
```

That is fine until it isn't. It breaks when the model echoes the schema back
before answering (two objects, one reply → `None`), when prose contains a stray
brace, and when the model returns money as `"$1,234.56"` — which `json.loads`
happily accepts, so a string lands in your output file where a number was
expected. The failure is silent, which is the worst kind.

With a declared schema the decoder is constrained by the schema. There is no
prose to cut through, and the types are enforced at generation time.

## Requirements

- Python 3.12+
- [Ollama](https://ollama.com) running locally
- `pdftotext` (from `poppler-utils`) — optional, `pypdf` is used as a fallback

```bash
uv venv --python 3.12 .venv
uv pip install -r requirements.txt
ollama pull qwen3.5:9b        # or any model; pass --model to change it
```

## Usage

```bash
python extractor.py document.pdf
python extractor.py document.pdf --json
python extractor.py document.pdf --model qwen3.8:27b
python extractor.py document.pdf --base-url http://127.0.0.1:11434/v1
```

Any OpenAI-compatible endpoint works as long as you supply a matching model
class; the default wiring targets Ollama.

## Tests

```bash
python tests/make_fixture.py     # builds a synthetic PDF, no real data
python tests/test_parsing.py     # coercion + rejection behaviour
python tests/compare.py          # same document, both approaches, side by side
```

`tests/make_fixture.py` generates an entirely fictional bank statement so the
repo can be exercised without anyone's real documents.

## Privacy notes

This exists because the documents are financial and should not be shipped to an
API. Every call goes to `127.0.0.1`. PDF text is read, passed to the local
model, and written to no file other than the JSON you ask for on stdout. If you
point `--base-url` at a hosted provider you are choosing to send the text off
the machine; nothing here does that by default.

## Layout

```
extractor.py              schema, agent wiring, PDF text, CLI
requirements.txt
tests/
  make_fixture.py         synthetic PDF generator
  test_parsing.py         coercion and rejection cases
  compare.py              braced-JSON vs schema-validated, side by side
```

## License

MIT
