FROM python:3.10-slim

WORKDIR /scratch90/russ/aireadi_fovea_annotation

RUN pip install --upgrade pip

EXPOSE 5012

ENV FLASK_APP=app.py
ENV FLASK_ENV=development

CMD pip install -r requirements.txt && python app.py
