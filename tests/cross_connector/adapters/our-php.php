#!/usr/bin/env php
<?php
// Adapter for the DFC-LinkML PHP connector (local src).
// Subcommands:
//   capabilities            -> JSON classes/predicates map
//   export <scenario.json>  -> JSON-LD (reads scenario from file, writes to stdout)
//   import                  -> JSON-LD re-export (reads JSON-LD from stdin)

require __DIR__ . '/../../../php-connector/vendor/autoload.php';

use DataFoodConsortium\Connector\Connector;
use DataFoodConsortium\Connector\Dpm\FileScopeStore;
use DataFoodConsortium\Connector\Dpm\InMemoryScopeStore;
use DataFoodConsortium\Connector\Dpm\PdoScopeStore;
use DataFoodConsortium\Connector\Dpm\PlatformScopes;
use DataFoodConsortium\Connector\Dpm\Scope;
use DataFoodConsortium\Connector\Dpm\ScopeAssignment;
use DataFoodConsortium\Connector\Dpm\ScopeCatalogue;
use DataFoodConsortium\Connector\Dpm\ScopeRouter;
use DataFoodConsortium\Connector\Dpm\ScopeStoreException;
use DataFoodConsortium\Connector\SemanticObject;

$subcommand = $argv[1] ?? null;

function readStdin(): string
{
    return file_get_contents('php://stdin');
}

// Canonical scenario param name => our-connector constructor param.
// PHP strips the `has_` prefix for object slots (`hasPart` -> `part`,
// `hasPrice` -> `price`) but keeps it for the five bare/has_ collision pairs
// (brand, claim, country, quantity, phone_number), so canonical `quantity`
// maps to `quantity` (the bare dfc-b:quantity slot) and `hasQuantity` to
// `hasQuantity`. tests/test_cross_connector_adapters.py pins every entry
// here against the generated classes, so a rename on the PHP side cannot
// silently turn into a dropped predicate.
const PARAM_MAP = [
    'dfc-b:Order' => ['orderNumber' => 'orderNumber', 'orderedBy' => 'orderedBy', 'hasPart' => 'part'],
    'dfc-b:OrderLine' => ['name' => 'name', 'quantity' => 'quantity', 'concerns' => 'concerns'],
    'dfc-b:SuppliedProduct' => ['name' => 'name', 'description' => 'description'],
    'dfc-b:Enterprise' => ['name' => 'name', 'description' => 'description', 'vatNumber' => 'vatNumber'],
    'dfc-b:Organization' => ['name' => 'name', 'description' => 'description', 'vatNumber' => 'vatNumber', 'hasAddress' => 'address'],
    'dfc-b:CatalogItem' => ['sku' => 'sku', 'references' => 'references', 'offeredThrough' => 'offeredThrough'],
    'dfc-b:Price' => ['vatRate' => 'vatRate'],
    'dfc-b:Offer' => ['name' => 'name', 'hasPrice' => 'price'],
    'dfc-b:Address' => ['street' => 'street', 'city' => 'city', 'postcode' => 'postcode',
        'region' => 'region', 'country' => 'country', 'hasCountry' => 'hasCountry'],
];

function capabilities(): void
{
    // Instantiating the connector registers all model types.
    new Connector();
    $classes = [];
    foreach (SemanticObject::getTypeRegistry() as $type => $class) {
        $probe = new $class('_:probe');
        $classes[$type] = array_keys($probe->getSemanticProperties());
        sort($classes[$type]);
    }
    echo json_encode(['name' => 'our-php', 'classes' => $classes], JSON_PRETTY_PRINT);
}

function resolveRefs(array $params): array
{
    // Declared by reference first: a closure cannot call itself by name, so the
    // recursive call needs the variable to already exist.
    $resolve = null;
    $resolve = static function ($value) use (&$resolve) {
        if (!is_array($value)) {
            return $value;
        }
        if (array_key_exists('$ref', $value)) {
            return $value['$ref'];
        }
        // A list of $ref entries has to be resolved element-wise; passing the
        // wrappers through makes the connector serialise them as blank nodes.
        return array_map($resolve, $value);
    };
    $out = [];
    foreach ($params as $k => $v) {
        $out[$k] = $resolve($v);
    }
    return $out;
}

function exportScenario(string $path): void
{
    $spec = json_decode(file_get_contents($path), true);
    $connector = new Connector();
    $instances = [];
    foreach ($spec['objects'] as $obj) {
        $class = 'DataFoodConsortium\\Connector\\' . preg_replace('/\Adfc-b:/', '', $obj['type']);
        if (!class_exists($class)) {
            fwrite(STDERR, "Unknown type {$obj['type']}\n");
            exit(1);
        }
        $map = PARAM_MAP[$obj['type']] ?? [];
        $translated = [];
        foreach (($obj['params'] ?? []) as $k => $v) {
            if (array_key_exists($k, $map)) {
                $translated[$map[$k]] = $v;
            }
        }
        $instances[] = new $class($obj['semanticId'], resolveRefs($translated));
    }
    echo $connector->export(...$instances);
}

function importData(): void
{
    $connector = new Connector();
    $objects = $connector->import(readStdin());
    echo $connector->export(...$objects);
}

function dpmModel(string $path): array
{
    $spec = json_decode(file_get_contents($path), true);
    $catalogue = ScopeCatalogue::bundled();
    if ($spec['kind'] === 'assignment') {
        $assignment = ScopeAssignment::fromArray(
            $spec['document'],
            $spec['owner'],
            $catalogue
        );
        return [
            'kind' => 'assignment',
            'owner' => $assignment->owner,
            'subject' => $assignment->subject,
            'localId' => $assignment->localId,
            'scopes' => array_map(
                fn(Scope $s): string => $s->notation,
                $assignment->scopes
            ),
            'unknown' => array_map(
                fn(Scope $s): string => $s->notation,
                $assignment->unknown($catalogue)
            ),
            'exported' => $assignment->toArray(),
        ];
    }
    if ($spec['kind'] === 'collection') {
        $collection = PlatformScopes::fromArray(
            $spec['document'],
            $spec['owner'],
            $catalogue
        );
        return [
            'kind' => 'collection',
            'owner' => $collection->owner,
            'id' => $collection->id,
            'subjects' => array_map(
                fn(ScopeAssignment $a): string => $a->subject,
                $collection->assignments
            ),
            'assignments' => array_map(
                fn(ScopeAssignment $a): array => [
                    'subject' => $a->subject,
                    'localId' => $a->localId,
                    'scopes' => array_map(
                        fn(Scope $s): string => $s->notation,
                        $a->scopes
                    ),
                    'unknown' => array_map(
                        fn(Scope $s): string => $s->notation,
                        $a->unknown($catalogue)
                    ),
                ],
                $collection->assignments
            ),
            'unknown' => array_map(
                fn(Scope $s): string => $s->notation,
                $collection->unknown($catalogue)
            ),
            'exported' => $collection->toArray(),
        ];
    }
    throw new RuntimeException('Unknown DPM fixture kind: ' . $spec['kind']);
}

function dpmRoutes(string $path): array
{
    $spec = json_decode(file_get_contents($path), true);
    $catalogue = ScopeCatalogue::bundled();
    $router = new ScopeRouter($catalogue);
    $segments = [];
    $verbs = [];
    foreach ($catalogue->all() as $scope) {
        $segments[$scope->notation] = $router->segment($scope);
        $verbs[$scope->notation] = $router->verb($scope);
    }
    return [
        'routes' => ScopeRouter::ROUTES,
        'segments' => $segments,
        'verbs' => $verbs,
        'scopeFor' => array_map(
            fn(array $item): array => [
                'segment' => $item['segment'],
                'verb' => $item['verb'],
                'notation' => $router->scopeFor($item['segment'], $item['verb'])->notation,
            ],
            $spec['scope_for'] ?? []
        ),
        'paths' => array_map(
            fn(array $item): string => $item['kind'] === 'platforms'
                ? $router->platformsPath($item['owner'])
                : $router->platformPath($item['owner'], $item['localId']),
            $spec['path_cases'] ?? []
        ),
    ];
}

function dpmScope(ScopeCatalogue $catalogue, string $notation): Scope
{
    $known = $catalogue->byNotation($notation);
    return new Scope($notation, $known !== null ? $known->iri : $notation);
}

function dpmAssignmentSummary(ScopeAssignment $assignment): array
{
    return [
        'owner' => $assignment->owner,
        'subject' => $assignment->subject,
        'localId' => $assignment->localId,
        'scopes' => array_map(
            fn(Scope $s): string => $s->notation,
            $assignment->scopes
        ),
        'decidedBy' => $assignment->decidedBy,
        'decidedAt' => $assignment->decidedAt,
    ];
}

function classifyStoreError(Throwable $e): string
{
    if ($e instanceof ScopeStoreException) {
        return 'store-error';
    }
    if (str_contains($e->getMessage(), 'Cannot store unknown DFC scope')) {
        return 'unknown-scope';
    }
    return 'invalid-argument';
}

/**
 * @param callable(): \DataFoodConsortium\Connector\Dpm\ScopeStore $makeStore
 */
function runStoreSteps(ScopeCatalogue $catalogue, callable $makeStore, array $steps): array
{
    $transcript = [];
    foreach ($steps as $step) {
        $store = $makeStore();
        try {
            switch ($step['op']) {
                case 'put':
                    $scopes = array_map(
                        fn(string $notation): Scope => dpmScope($catalogue, $notation),
                        $step['scopes'] ?? []
                    );
                    $store->put(
                        $step['owner'],
                        $step['subject'],
                        $scopes,
                        $step['localId'] ?? null,
                        $step['decidedBy'] ?? null,
                        $step['decidedAt'] ?? null
                    );
                    $transcript[] = ['op' => 'put', 'ok' => true];
                    break;
                case 'get':
                    $assignment = $store->get($step['owner'], $step['subject']);
                    $transcript[] = [
                        'op' => 'get',
                        'assignment' => $assignment === null
                            ? null
                            : dpmAssignmentSummary($assignment),
                    ];
                    break;
                case 'list':
                    $transcript[] = [
                        'op' => 'list',
                        'subjects' => array_map(
                            fn(ScopeAssignment $a): string => $a->subject,
                            $store->list($step['owner'])
                        ),
                    ];
                    break;
                case 'remove':
                    $transcript[] = [
                        'op' => 'remove',
                        'removed' => $store->remove($step['owner'], $step['subject']),
                    ];
                    break;
                case 'check':
                    $transcript[] = [
                        'op' => 'check',
                        'verdict' => $store->check(
                            $step['owner'],
                            $step['subject'],
                            $step['scope']
                        ),
                    ];
                    break;
                default:
                    throw new RuntimeException('Unknown DPM store operation: ' . $step['op']);
            }
        } catch (Throwable $e) {
            $transcript[] = ['op' => $step['op'], 'error' => classifyStoreError($e)];
        }
    }
    return $transcript;
}

function removeTree(string $dir): void
{
    if (!is_dir($dir)) {
        return;
    }
    foreach (scandir($dir) ?: [] as $entry) {
        if ($entry === '.' || $entry === '..') {
            continue;
        }
        $path = $dir . '/' . $entry;
        if (is_dir($path)) {
            removeTree($path);
        } else {
            @unlink($path);
        }
    }
    @rmdir($dir);
}

function dpmStore(string $path): array
{
    $spec = json_decode(file_get_contents($path), true);
    $catalogue = ScopeCatalogue::bundled();
    $memoryStore = new InMemoryScopeStore($catalogue);
    $memory = runStoreSteps($catalogue, fn() => $memoryStore, $spec['steps']);
    $dir = sys_get_temp_dir() . '/dfc-dpm-store-' . bin2hex(random_bytes(8));
    if (!mkdir($dir, 0777, true)) {
        throw new RuntimeException('Cannot create temp directory ' . $dir);
    }
    try {
        $file = $dir . '/scopes.json';
        $fileTranscript = runStoreSteps(
            $catalogue,
            fn() => new FileScopeStore($file, $catalogue),
            $spec['steps']
        );
    } finally {
        removeTree($dir);
    }
    return ['memory' => $memory, 'file' => $fileTranscript];
}

function dpmStorePdo(string $path): array
{
    if (!extension_loaded('pdo_sqlite')) {
        return ['available' => false];
    }
    $spec = json_decode(file_get_contents($path), true);
    $catalogue = ScopeCatalogue::bundled();
    $pdo = new PDO('sqlite::memory:');
    $store = new PdoScopeStore($pdo, $catalogue);
    return [
        'available' => true,
        'transcript' => runStoreSteps(
            $catalogue,
            fn() => $store,
            $spec['steps']
        ),
    ];
}

switch ($subcommand) {
    case 'capabilities':
        capabilities();
        break;
    case 'export':
        exportScenario($argv[2]);
        break;
    case 'import':
        try {
            importData();
        } catch (\Throwable $e) {
            fwrite(STDERR, (string) $e);
            exit(1);
        }
        break;
    case 'dpm-model':
        try {
            echo json_encode(dpmModel($argv[2]));
        } catch (\Throwable $e) {
            fwrite(STDERR, (string) $e);
            exit(1);
        }
        break;
    case 'dpm-routes':
        try {
            echo json_encode(dpmRoutes($argv[2]));
        } catch (\Throwable $e) {
            fwrite(STDERR, (string) $e);
            exit(1);
        }
        break;
    case 'dpm-store':
        try {
            echo json_encode(dpmStore($argv[2]));
        } catch (\Throwable $e) {
            fwrite(STDERR, (string) $e);
            exit(1);
        }
        break;
    case 'dpm-store-pdo':
        try {
            echo json_encode(dpmStorePdo($argv[2]));
        } catch (\Throwable $e) {
            fwrite(STDERR, (string) $e);
            exit(1);
        }
        break;
    default:
        fwrite(
            STDERR,
            "usage: our-php.php {capabilities|export <scenario.json>|import|"
            . "dpm-model <fixture.json>|dpm-routes <fixture.json>|dpm-store <fixture.json>|"
            . "dpm-store-pdo <fixture.json>}\n"
        );
        exit(1);
}
