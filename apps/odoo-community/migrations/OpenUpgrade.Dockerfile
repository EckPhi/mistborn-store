FROM odoo:19.0-20261215

USER root
RUN printf '%s\n' 'openupgradelib==3.13.7 --hash=sha256:86910f551cf949f062863eb1de3bf1582af77cd2b2bcc3031e1ee523c442e35c' > /tmp/openupgrade-requirements.txt \
    && python3 -m pip install --no-deps --require-hashes --no-cache-dir --target /opt/openupgrade-lib -r /tmp/openupgrade-requirements.txt \
    && rm /tmp/openupgrade-requirements.txt
ENV PYTHONPATH=/opt/openupgrade-lib
USER odoo
