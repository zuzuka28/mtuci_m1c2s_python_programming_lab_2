.PHONY: install run init-db

install:
	pip install -r requirements.txt

init-db:
	python init_db.py

run:
	python main.py
