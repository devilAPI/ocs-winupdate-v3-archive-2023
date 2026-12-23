// Windows Update page: dashboard, machines, update history tabs.
export async function createComponent(api) {
	const PageHeader = api.getComponent("PageHeader")
	const Alert = api.getComponent("Alert")

	const DashboardMod = await api.importModule("/extensions/winupdate/components/WinupdDashboard.js")
	const WinupdDashboard = await DashboardMod.createComponent(api)
	const MachinesMod = await api.importModule("/extensions/winupdate/components/WinupdMachines.js")
	const WinupdMachines = await MachinesMod.createComponent(api)
	const HistoryMod = await api.importModule("/extensions/winupdate/components/WinupdHistory.js")
	const WinupdHistory = await HistoryMod.createComponent(api)

	const TABS = [
		{ key: "dashboard", label: "winupdate.tab_dashboard" },
		{ key: "machines", label: "winupdate.tab_machines" },
		{ key: "history", label: "winupdate.tab_history" },
	]

	return {
		name: "WinupdPage",

		components: { PageHeader, Alert, WinupdDashboard, WinupdMachines, WinupdHistory },

		data() {
			return {
				activeTab: "dashboard",
				errored: false,
				errormsg: null,
			}
		},

		computed: {
			tabs() {
				return TABS
			},
			tabKeys() {
				return TABS.map((t) => t.key)
			},
		},

		created() {
			const wanted = this.$route.query.tab
			if (wanted && this.tabKeys.includes(wanted)) this.activeTab = wanted
			this.checkPermissions()
		},

		methods: {
			// The permission gate must not rely solely on the localStorage
			// cache: it is only refreshed by the core at login / app boot.
			// On a cache miss, re-check against the authoritative myaccount
			// endpoint and refresh the cache.
			async checkPermissions() {
				if (api.hasPermissions(["winupdate_view_winupdstate"])) return
				try {
					const account = await api.http.get("myaccount/")
					const perms = account?.data?.full_permissions || []
					if (perms.includes("winupdate_view_winupdstate")) {
						localStorage.setItem("permissions", perms.join(","))
						return
					}
				} catch (e) {
					// fall through to the permission error
				}
				this.errormsg = this.$t("message.dont_have_right_to_see")
				this.errored = true
			},
		},

		template: `
			<div class="page-body winupdate-page">
				<PageHeader :page-title="$t('winupdate.page_title')" />
				<Alert v-if="errored" variant="danger" :message="errormsg" />
				<div v-else>
					<p class="text-muted">{{ $t('winupdate.page_subtitle') }}</p>
					<ul class="nav nav-tabs mb-3">
						<li v-for="tab in tabs" :key="tab.key" class="nav-item">
							<a
								class="nav-link"
								:class="{ active: activeTab === tab.key }"
								href="#"
								@click.prevent="activeTab = tab.key"
							>
								{{ $t(tab.label) }}
							</a>
						</li>
					</ul>
					<WinupdDashboard v-if="activeTab === 'dashboard'" />
					<WinupdMachines v-if="activeTab === 'machines'" />
					<WinupdHistory v-if="activeTab === 'history'" />
				</div>
			</div>
		`,
	}
}
