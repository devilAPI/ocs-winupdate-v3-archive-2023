// Machines tab: per-machine Windows Update state table.
export async function createComponent(api) {
	const Alert = api.getComponent("Alert")
	const Loader = api.getComponent("Loader")
	const Datatable = api.getComponent("Datatable")

	return {
		name: "WinupdMachines",

		components: { Alert, Loader, Datatable },

		data() {
			return {
				loading: false,
				errored: false,
				errormsg: null,
				rowdata: [],
			}
		},

		computed: {
			rowheader() {
				return [
					"asset_name",
					"last_search",
					"last_install",
					"pending_reboot",
					"service_state",
					"history_count",
					"failed_count",
					"last_scan",
					"actions",
				]
			},
		},

		methods: {
			async load() {
				this.loading = true
				this.errored = false
				try {
					const res = await api.http.get("winupdate/machines/", {
						params: { limit: 500 },
					})
					const rows = res?.data?.results ?? res?.data ?? []
					this.rowdata = rows.map((row) => ({
						...row,
						pending_reboot: row.pending_reboot
							? this.$t("generic.yes")
							: this.$t("generic.no"),
						actions: "",
					}))
				} catch (e) {
					this.errormsg = e.message
					this.errored = true
				} finally {
					this.loading = false
				}
			},
		},

		mounted() {
			this.load()
		},

		template: `
			<div>
				<Alert v-if="errored" variant="danger" :message="errormsg" />
				<Loader v-else-if="loading" />
				<Datatable
					v-else
					:rowdata="rowdata"
					:rowheader="rowheader"
					translationkey="winupdate."
					:canrefresh="true"
					:cansearch="false"
					:hascustomactions="true"
					:canexport="true"
					:candelete="false"
					title="winupdate/machines"
					@reload-datatable="load"
				>
					<template v-slot:cell(firstActions)="slotProps">
						<router-link
							class="btn btn-sm btn-outline-primary"
							:to="{ path: '/inventory/asset/' + slotProps.row.item.asset }"
						>
							{{ $t('winupdate.open_machine') }}
						</router-link>
					</template>
				</Datatable>
			</div>
		`,
	}
}
