// Widget injected into the core asset detail page: per-machine Windows
// Update state and recent update history.
export async function createComponent(api) {
	const Alert = api.getComponent("Alert")
	const Loader = api.getComponent("Loader")

	return {
		name: "WinupdAssetSlot",

		components: { Alert, Loader },

		props: {
			assetId: { type: [String, Number], default: null },
		},

		watch: {
			assetId: { immediate: true, handler: "load" },
		},

		data() {
			return {
				loading: false,
				errored: false,
				errormsg: null,
				state: null,
				items: [],
			}
		},

		methods: {
			async load() {
				if (!this.assetId) return
				this.loading = true
				this.errored = false
				try {
					const res = await api.http.get("winupdate/machines/", {
						params: { asset: this.assetId },
					})
					this.state = (res?.data?.results ?? res?.data ?? [])[0] ?? null
					const res2 = await api.http.get("winupdate/items/", {
						params: { asset: this.assetId, limit: 15 },
					})
					this.items = res2?.data?.results ?? res2?.data ?? []
				} catch (e) {
					this.errormsg = e.message
					this.errored = true
				} finally {
					this.loading = false
				}
			},
			fmtDate(value) {
				return value ? new Date(value).toLocaleString(this.$i18n.locale) : "-"
			},
		},

		template: `
			<div class="card mb-3" v-if="!errored && state">
				<div class="card-header">
					{{ $t('winupdate.machine_section_title') }}
				</div>
				<div class="card-body">
					<Loader v-if="loading" />
					<dl v-else class="row mb-3">
						<dt class="col-sm-3">{{ $t('winupdate.last_search') }}</dt>
						<dd class="col-sm-9">{{ fmtDate(state.last_search) }}</dd>
						<dt class="col-sm-3">{{ $t('winupdate.last_install') }}</dt>
						<dd class="col-sm-9">{{ fmtDate(state.last_install) }}</dd>
						<dt class="col-sm-3">{{ $t('winupdate.pending_reboot') }}</dt>
						<dd class="col-sm-9">
							{{ state.pending_reboot ? $t('generic.yes') : $t('generic.no') }}
						</dd>
						<dt class="col-sm-3">{{ $t('winupdate.service_state') }}</dt>
						<dd class="col-sm-9">{{ state.service_state || '-' }}</dd>
						<dt class="col-sm-3">{{ $t('winupdate.failed_count') }}</dt>
						<dd class="col-sm-9">{{ state.failed_count }}</dd>
					</dl>

					<h6 v-if="items.length">{{ $t('winupdate.recent_updates') }}</h6>
					<table v-if="items.length" class="table table-striped">
						<thead>
							<tr>
								<th>{{ $t('winupdate.kb') }}</th>
								<th>{{ $t('winupdate.title') }}</th>
								<th>{{ $t('winupdate.date') }}</th>
								<th>{{ $t('winupdate.status') }}</th>
							</tr>
						</thead>
						<tbody>
							<tr v-for="row in items" :key="row.id">
								<td>{{ row.kb || '-' }}</td>
								<td>{{ row.title }}</td>
								<td>{{ row.date || '-' }}</td>
								<td>{{ row.status }}</td>
							</tr>
						</tbody>
					</table>
				</div>
			</div>
			<Alert v-else-if="errored" variant="danger" :message="errormsg" />
			<div v-else></div>
		`,
	}
}
