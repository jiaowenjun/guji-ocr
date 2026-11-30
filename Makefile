.DEFAULT_GOAL := help
PYTHON ?= python3
OCR_PYTHON ?= .venv/bin/python

.PHONY: help preview ids ocr link-dataset test test-tools test-preview test-ids test-ocr build

help:
	@printf '%s\n' \
	  'make preview       古籍校对（5173）' \
	  'make ids           IDS 工坊（5174）' \
	  'make ocr           OCR 服务（先按服务 README 配置环境）' \
	  'make link-dataset  重建金标/扫描图访问链接' \
	  'make test          运行全部测试；也可单选 test-tools/test-preview/test-ids/test-ocr' \
	  'make build         构建两个 Web 应用' \
	  'Python 工具环境可覆盖：make test-tools PYTHON=/path/to/python'

preview:
	pnpm --dir apps/guji-preview-grid dev

ids:
	npm --prefix apps/ids-font-tools/web run dev -- --host 127.0.0.1 --port 5174 --strictPort

ocr:
	cd services/paddleocr-baseline && $(OCR_PYTHON) -m paddleocr_baseline

link-dataset:
	bash apps/guji-preview-grid/scripts/link-dataset.sh

test: test-tools test-preview test-ids test-ocr

test-tools:
	$(PYTHON) -m unittest discover -s tools/tests

test-preview:
	pnpm --dir apps/guji-preview-grid test

test-ids:
	npm --prefix apps/ids-font-tools/web test

test-ocr:
	cd services/paddleocr-baseline && $(OCR_PYTHON) -m pytest -q

build:
	pnpm --dir apps/guji-preview-grid build
	npm --prefix apps/ids-font-tools/web run build
