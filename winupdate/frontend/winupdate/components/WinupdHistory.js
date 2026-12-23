// History tab: all Windows Update history entries, filterable by machine,
// status, KB.
export async function createComponent(api) {
	const Alert = api.getComponent("Alert")
	const Loader = api.getComponent("Loader")
	const Datatable = api.getComponent("Datatable")

	return {
		name: "WinupdHistory",

		components: { Alert, Loader, Datatable },

		data() {
			return {
				loading: false,
				errored: false,
				errormsg: null,
				rowdata: [],
				assetFilter: "",
				statusFilter: "",
				kbFilter: "",
			}
		},

		computed: {
			rowheader() {
				return [
					"kb",
					"title",
					"asset_name",
					"date",
					"operation",
					"status",
					"source",
					"actions",
				]
			},
		},

		methods: {
			async load() {
				this.loading = true
				this.errored = false
				try {
					const params = { limit: 500 }
					if (this.assetFilter) params.asset = this.assetFilter
					if (this.statusFilter) params.status = this.statusFilter
					if (this.kbFilter) params.kb = this.kbFilter
					const res = await api.http.get("winupdate/items/", { params })
					const rows = res?.data?.results ?? res?.data ?? []
					this.rowdata = rows.map((row) => ({
						...row,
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
				<div class="row mb-3">
					<div class="col-md-3">
						<input
							v-model="assetFilter"
							class="form-control"
							:placeholder="$t('winupdate.filter_asset_id')"
							@keyup.enter="load"
						/>
					</div>
					<div class="col-md-3">
						<input
							v-model="kbFilter"
							class="form-control"
							:placeholder="$t('winupdate.filter_kb')"
							@keyup.enter="load"
						/>
					</div>
					<div class="col-md-3">
						<select v-model="statusFilter" class="form-select" @change="load">
							<option value="">{{ $t('winupdate.all_statuses') }}</option>
							<option value="succeeded">{{ $t('winupdate.status_succeeded') }}</option>
							<option value="failed">{{ $t('winupdate.status_failed') }}</option>
							<option value="in progress">{{ $t('winupdate.status_in_progress') }}</option>
							<option value="succeeded with errors">{{ $t('winupdate.status_succeeded_with_errors') }}</option>
							<option value="aborted">{{ $t('winupdate.status_aborted') }}</option>
						</select>
					</div>
					<div class="col-md-3 text-end">
						<button class="btn btn-primary" @click="load">
							{{ $t('generic.search') }}
						</button>
					</div>
				</div>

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
					title="winupdate/items"
					@reload-datatable="load"
				>
					<template v-slot:cell(firstActions)="slotProps">
						<a
							v-if="slotProps.row.item.support_url"
							class="btn btn-sm btn-outline-secondary"
							:href="slotProps.row.item.support_url"
							target="_blank"
							rel="noopener noreferrer"
						>
							{{ $t('winupdate.support_link') }}
						</a>
					</template>
				</Datatable>
			</div>
		`,
	}
}
