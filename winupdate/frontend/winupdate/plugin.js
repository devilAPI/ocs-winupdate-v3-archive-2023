// WinUpdate extension entry point.
// The core loader fetches this file and calls register(api) once the
// extension is enabled (see src/extensions/loader.js).
window.OCS_EXTENSIONS = window.OCS_EXTENSIONS || {}

window.OCS_EXTENSIONS["winupdate"] = {
	async register(api) {
		const locales = ["en", "fr", "de"]
		for (const loc of locales) {
			const data = await fetch(
				api.withBase(`extensions/winupdate/locales/${loc}.json`)
			).then((r) => r.json())
			api.mergeI18n(loc, data)
		}

		const AppLayout = api.getComponent("AppLayout")

		const pageMod = await api.importModule("/extensions/winupdate/components/WinupdPage.js")
		const WinupdPage = await pageMod.createComponent(api)

		api.addRoute({
			path: "/winupdate",
			name: "WinupdPage",
			component: WinupdPage,
			meta: { layout: AppLayout, requireAuth: true },
		})

		api.addMenuItem({
			type: "header",
			index: "winupdate",
			headerKey: "winupdate.menu_title",
			link: "/winupdate",
			route: "WinupdPage",
			icon: "arrows-rotate",
		})

		// machine detail page section
		const slotMod = await api.importModule(
			"/extensions/winupdate/components/WinupdAssetSlot.js"
		)
		api.registerSlot("inventory.asset.detail.afterAccountInfo", {
			component: async () => slotMod.createComponent(api),
		})
	},
}
