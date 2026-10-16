# Builds ERD_Group_X.pdf. Needs PyQt6 for the screens (PY can point at a venv python).
PY ?= python3
OUT = ERD_Group_X.pdf

$(OUT): report.tex diagrams/erd.pdf diagrams/schema.pdf screens/png/Login.png
	pdflatex -interaction=nonstopmode -halt-on-error report.tex >/dev/null
	pdflatex -interaction=nonstopmode -halt-on-error report.tex >/dev/null
	cp report.pdf $(OUT)

screens/png/Login.png: screens/build_screens.py
	cd screens && QT_QPA_PLATFORM=offscreen $(PY) build_screens.py

diagrams/erd.pdf: diagrams/erd.tex
	cd diagrams && pdflatex -interaction=nonstopmode -halt-on-error erd.tex >/dev/null

diagrams/schema.pdf: diagrams/build_schema.py prototype/PROTOTYPE_schema.sql
	cd diagrams && python3 -I build_schema.py && pdflatex -interaction=nonstopmode -halt-on-error schema.tex >/dev/null

test:
	python3 -I prototype/PROTOTYPE_scenarios_test.py

.PHONY: test
