import sqlalchemy as sa
from calendar_db.knowledge_schema import chunks as C
from ..ai.prompt_manager import evidence_prompt
from ..ai.answer_validator import validate_answer
from ..ai.model_provider import ModelUnavailable

LABELS={'en':{'heading':'Source evidence','none':'No supporting source evidence was found.','unavailable':'The knowledge service is temporarily unavailable.'},
        'ta':{'heading':'மூலச் சான்றுகள்','none':'ஆதரவான மூலச் சான்றுகள் கிடைக்கவில்லை.','unavailable':'தகவல் சேவை தற்போது கிடைக்கவில்லை.'},
        'tanglish':{'heading':'Moola aathaarangal','none':'Aathaaramaana thagaval kidaikkavillai.','unavailable':'Thagaval sevai ippodhu kidaikkavillai.'}}


class KnowledgeService:
    def __init__(self,retriever,provider):
        self.retriever,self.provider=retriever,provider

    def answer(self,query,result,user):
        user.require()
        labels=LABELS[result['response_language']]
        result['citations']=[]
        try:
            rows=self.retriever.search(query,user)
            if not rows:
                return self.no_answer(result,labels)
            # Keep total evidence bounded; no unrestricted conversation transcript.
            evidence=[]
            budget=4500
            for row in rows:
                size=min(len(row['text']),budget)
                if size<12:
                    break
                evidence.append({**row,'text':row['text'][:size]})
                budget-=size
            completion=self.provider.complete(evidence_prompt(query,result['response_language'],evidence))
            claims=validate_answer(completion.text,evidence)
            if not claims:
                return self.no_answer(result,labels)
            citations=[]
            lines=[]
            for number,claim in enumerate(claims,1):
                source=claim['source']
                document=self.retriever.documents.get(source['document_id'],user)
                if document['status']!='READY':
                    return self.no_answer(result,labels)
                # Recheck canonical text after generation as well as ACL/status.
                with self.retriever.documents.engine.connect() as connection:
                    current=connection.scalar(sa.select(C.c.text).where(C.c.id==source['id'],C.c.document_id==document['id']))
                if current is None or claim['quote'] not in current:
                    return self.no_answer(result,labels)
                citations.append({'id':source['id'],'document_id':document['id'],'title':document['title'],
                    'page':source['page'],'section':source['section'],'version':document['version'],
                    'source':document['source'],'url':'/api/documents/'+document['id']+'/content'})
                lines.append(f"[{number}] {claim['quote']}")
            result.update(status='ok',answer=labels['heading']+'\n'+'\n\n'.join(lines),citations=citations,
                diagnostics={'code':'GROUNDED_EXTRACTIVE','model':completion.model,'latency_ms':completion.latency_ms,
                             'input_tokens':completion.input_tokens,'output_tokens':completion.output_tokens,
                             'quote_language':'source_original','candidate_count':len(evidence)})
            return result
        except ModelUnavailable:
            result.update(status='unavailable',answer=labels['unavailable'],diagnostics={'code':'MODEL_UNAVAILABLE'})
            return result
        except Exception:
            result.update(status='unavailable',answer=labels['unavailable'],diagnostics={'code':'KNOWLEDGE_UNAVAILABLE'})
            return result

    @staticmethod
    def no_answer(result,labels):
        result.update(status='no_results',answer=labels['none'],citations=[],diagnostics={'code':'INSUFFICIENT_EVIDENCE'})
        return result
