PY ?= $(shell python3 -c "" 2>/dev/null && echo python3 || echo python)
export PYTHONPATH := src
CALLS ?= 20000
# N ?= 3

.PHONY: run test eval bench demo docker heldout
run:            ## score 3 datasets: A, B (CALLS calls each, default 20000) + hand-written
	$(PY) -m voiceaudit run --calls $(CALLS) --out out
# demo:           ## streaming demo of N violating calls, turn by turn (default 3)
# 	$(PY) -m voiceaudit demo -n $(N)
# demo:           ## streaming demo, turn by turn: asks how many calls (or: make demo N=10)
# 	ifeq ($(origin N),command line)
# 		$(PY) -m voiceaudit demo -n $(N)
# 	else
# 		@printf "How many violating calls to replay? [3] "; read n; $(PY) -m voiceaudit demo -n $${n:-3}
# 	endif
demo:           ## streaming demo, turn by turn: asks how many calls (or: make demo N=10)
	$(PY) -m voiceaudit demo $(if $(N),-n $(N),)
test:           ## full unit + invariant suite
	$(PY) -m pytest -q
eval:           ## dev (A) vs held-out (B) phrasings
	$(PY) -m voiceaudit run --calls 20000 --variant A --out out/A | grep -E "Micro|latency"
	$(PY) -m voiceaudit run --calls 20000 --variant B --out out/B | grep -E "Micro|latency"
bench:          ## ~100k calls = one day of production traffic
	$(PY) -m voiceaudit run --calls 100000 --variant mixed --out out/bench
heldout:        ## score the 459 hand-written test calls (data/handwritten_eval.jsonl) and list every miss
	$(PY) -m voiceaudit evaluate
docker:
	docker build -t yubi-voice-audit . && docker run --rm yubi-voice-audit
