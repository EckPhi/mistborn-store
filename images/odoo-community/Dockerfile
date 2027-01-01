# Odoo Community with the addons for bank feeds, reconciliation and BillCraft.
# After a change here, run `bun scripts/erp-images.ts update odoo-community`.

FROM --platform=$BUILDPLATFORM busybox:1.38.0 AS addons
WORKDIR /addons
ADD https://github.com/OCA/bank-statement-import.git#c8278a1859f873dd7417ca0ed1b4656e983c095b /src/bank-statement-import
ADD https://github.com/OCA/account-reconcile.git#d8b8e4724de8396bede6b0a7f14235fdf04649a5 /src/account-reconcile
ADD https://github.com/molnkontakt/odoo-l10n-se.git#412788ba465729bb0698e35713adec9448bc4bb2 /src/odoo-l10n-se
ADD https://github.com/odoomates/odooapps.git#dfe5f94900408e2bd0e9f2865c182fe33d3c032b /src/odooapps
ARG BILLCRAFT_COMMIT=7969607118189945fc67f840badaec0badf30316
ADD https://github.com/EckPhi/billcraft-plugins.git#${BILLCRAFT_COMMIT}:server/odoo-community/billcraft_connector /addons/billcraft_connector
# The Enable Banking module is written for Odoo 19. Drop the patch once upstream supports Odoo 20.
COPY enable-banking-odoo-20.patch /src/
RUN set -e; \
    cp -r /src/bank-statement-import/account_statement_import_base \
        /src/bank-statement-import/account_statement_import_file \
        /src/bank-statement-import/account_statement_import_online \
        /src/bank-statement-import/account_statement_import_sheet_file \
        /src/account-reconcile/account_statement_base \
        /src/odoo-l10n-se/account_statement_import_online_enable_banking \
        /src/odooapps/om_account_reconcile .; \
    patch -p1 < /src/enable-banking-odoo-20.patch; \
    mkdir /licenses; \
    for source in bank-statement-import account-reconcile odoo-l10n-se odooapps; do \
        cp "/src/$source/LICENSE" "/licenses/$source"; \
    done; \
    cp /src/odooapps/COPYING /licenses/odooapps-COPYING; \
    chmod -R a+rX /addons /licenses

FROM odoo:20.0-20261223
LABEL org.opencontainers.image.source="https://github.com/EckPhi/mistborn-store" \
    org.opencontainers.image.description="Unofficial Odoo Community image of Mistborn Store with bank and BillCraft addons"
COPY --from=addons /addons /opt/store-addons
COPY --from=addons /licenses /usr/share/doc/store-addons
COPY --chmod=755 start.py /usr/local/bin/start-odoo
# start-odoo hands the data folder to the odoo user, then continues as that user.
USER root
ENTRYPOINT ["start-odoo"]
CMD []
