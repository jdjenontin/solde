<script lang="ts">
	import { goto } from '$app/navigation';

	// The dashboard became Accueil (/) and Rapports (/reports); keep old links working.
	goto('/', { replace: true });
</script>
