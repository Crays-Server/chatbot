import json
from pathlib import Path


def estimate(config):
    base=sum(config['monthly_allowances'].values())
    gpu=config['gpu_scenario']['assumed_usd_per_hour']*config['gpu_scenario']['hours']*config['planning_inr_per_usd']
    remaining=max(0,config['monthly_budget']-base)
    return {'status':config['status'],'cpu_foundation_allowance_inr':base,'remaining_inr':remaining,
            'illustrative_continuous_gpu_inr':gpu,'illustrative_total_with_gpu_inr':base+gpu,
            'continuous_gpu_scenario_within_budget':base+gpu<=config['monthly_budget'],
            'max_gpu_hours_at_assumed_rate':remaining/(config['gpu_scenario']['assumed_usd_per_hour']*config['planning_inr_per_usd']),
            'production_cost_validated':False,'excluded_or_unvalidated':config['excluded_or_unvalidated']}


if __name__=='__main__':
    config=json.loads(Path('deploy/aws/cost-assumptions.json').read_text())
    result=estimate(config)
    output=Path('reports/enterprise/cost-sensitivity.json')
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(result,indent=2))
    print(json.dumps(result,indent=2))
