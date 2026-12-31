# ERPNext with the connectors for Enable Banking and BillCraft.
# After a change here, run `bun scripts/erp-images.ts update erpnext`.

FROM frappe/erpnext:v16.64.2
LABEL org.opencontainers.image.source="https://github.com/EckPhi/mistborn-store" \
    org.opencontainers.image.url="https://github.com/EckPhi/mistborn-store" \
    org.opencontainers.image.description="Unofficial ERPNext image of Mistborn Store with bank and BillCraft connectors"
ARG ENABLE_BANKING_COMMIT=3202ab039d13f87535fbaf51ba4b39a6e0bff324
ARG BILLCRAFT_COMMIT=d338aff04554d11dd70a9c5ab8f79281c4a6744f
ADD --chown=frappe:root https://github.com/david-loe/enable_banking.git#${ENABLE_BANKING_COMMIT} apps/enable_banking
ADD --chown=frappe:root https://github.com/EckPhi/billcraft-plugins.git#${BILLCRAFT_COMMIT}:server/erpnext apps/billcraft_connector
# Both connectors are pure Python, and ERPNext already ships what they need.
ENV PYTHONPATH=/home/frappe/frappe-bench/apps/enable_banking:/home/frappe/frappe-bench/apps/billcraft_connector \
    CONNECTOR_REVISIONS="${ENABLE_BANKING_COMMIT} ${BILLCRAFT_COMMIT}"
COPY --chmod=755 start.sh /usr/local/bin/start-erpnext
