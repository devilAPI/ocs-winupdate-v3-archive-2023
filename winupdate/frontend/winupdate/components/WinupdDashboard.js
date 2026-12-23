// Dashboard: machine summary cards, status distribution pie (apexcharts is
// registered globally by core), recent failed/aborted updates table.
export async function createComponent(api) {
	const Alert = api.getComponent("Alert")
	const Loader = api.getComponent("Loader")

	return {
		name: "WinupdDashboard",

		components: { Alert, Loader },

		data() {
			return {
				loading: false,
				errored: false,
				errormsg: null,
				machines: [],
				machineCount: 0,
				rebootPendingCount: 0,
				statusCounts: {},
				recentFailed: [],
			}
		},

		computed: {
			statusLabels() {
				return Object.keys(this.statusCounts)
			},
			statusSeries() {
				return Object.values(this.statusCounts)
			},
			chartOptions() {
				return {
					chart: { type: "pie" },
					// apexcharts reads labels from the options object
					labels: this.statusLabels,
					legend: { position: "bottom" },
				}
			},
		},

		methods: {
			async load() {
				this.loading = true
				this.errored = false
				try {
					const res = await api.http.get("winupdate/dashboard/")
					const d = res?.data || {}
					this.machines = d.machines || []
					this.machineCount = d.machine_count || 0
					this.rebootPendingCount = d.reboot_pending_count || 0
					this.statusCounts = d.status_counts || {}
					this.recentFailed = d.recent_failed || []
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
			statusClass(status) {
				const s = (status || "").toLowerCase()
				if (s === "succeeded") return "text-success"
				if (s === "failed" || s === "aborted") return "text-danger"
				if (s === "in progress" || s === "succeeded with errors") return "text-warning"
				return ""
			},
		},

		mounted() {
			this.load()
		},

		template: `
			<div>
				<Alert v-if="errored" variant="danger" :message="errormsg" />
				<Loader v-else-if="loading" />

				<div v-else class="row mb-4">
					<div class="col-md-3">
						<div class="card text-center">
							<div class="card-body">
								<h5>{{ machineCount }}</h5>
								<span class="text-muted">{{ $t('winupdate.stat_machines') }}</span>
							</div>
						</div>
					</div>
					<div class="col-md-3">
						<div class="card text-center" :class="{ 'border-danger': rebootPendingCount }">
							<div class="card-body">
								<h5 :class="{ 'text-danger': rebootPendingCount }">{{ rebootPendingCount }}</h5>
								<span class="text-muted">{{ $t('winupdate.stat_pending_reboot') }}</span>
							</div>
						</div>
					</div>
					<div class="col-md-6">
						<div class="card">
							<div class="card-body">
								<h6>{{ $t('winupdate.status_distribution') }}</h6>
								<apexchart
									v-if="statusSeries.length"
									type="pie"
									height="220"
									:options="chartOptions"
									:series="statusSeries"
								/>
								<div v-else class="text-muted">{{ $t('winupdate.no_data') }}</div>
							</div>
						</div>
					</div>

					<div class="col-12">
						<div class="card">
							<div class="card-header">{{ $t('winupdate.recent_failed') }}</div>
							<div class="card-body p-0">
								<table class="table table-striped mb-0">
									<thead>
										<tr>
											<th>{{ $t('winupdate.kb') }}</th>
											<th>{{ $t('winupdate.title') }}</th>
											<th>{{ $t('winupdate.machine') }}</th>
											<th>{{ $t('winupdate.date') }}</th>
											<th>{{ $t('winupdate.status') }}</th>
										</tr>
									</thead>
									<tbody>
										<tr v-for="row in recentFailed" :key="row.id">
											<td>{{ row.kb || '-' }}</td>
											<td>{{ row.title }}</td>
											<td>{{ row.asset_name || ('#' + row.asset) }}</td>
											<td>{{ row.date || '-' }}</td>
											<td :class="statusClass(row.status)">{{ row.status }}</td>
										</tr>
										<tr v-if="!recentFailed.length">
											<td colspan="5" class="text-muted">{{ $t('winupdate.no_failed_updates') }}</td>
										</tr>
									</tbody>
								</table>
							</div>
						</div>
					</div>
				</div>
			</div>
		`,
	}
}
